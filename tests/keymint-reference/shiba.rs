// SPDX-License-Identifier: GPL-2.0-only
//! Host interoperability test for the disposable Shiba client. No Trusty IPC.
use kmr_common::{
    crypto::{self, aes, hmac, OpaqueOr, Rng},
    keyblob::{
        sdd_mem::InMemorySlotManager, SecureDeletionData, SecureDeletionSecretManager,
        SecureDeletionSlot, SlotPurpose,
    },
    Error,
};
use kmr_crypto_boring::{
    aes::BoringAes, eq::BoringEq, hmac::BoringHmac, rng::BoringRng, sha256::BoringSha256,
};
use kmr_ta::{
    device, split_rsp, Config, HalInfo, HardwareInfo, KeyMintHalVersion, KeyMintTa, RpcInfo,
    RpcInfoV3,
};
use kmr_wire::keymint::{BootInfo, SecurityLevel, VerifiedBootState};
use std::{
    cell::RefCell,
    os::{fd::OwnedFd, unix::net::UnixDatagram},
    process::Command,
    rc::Rc,
    time::Duration,
};

type Trace = Rc<RefCell<Vec<&'static str>>>;

#[derive(Clone)]
struct Keys {
    trace: Trace,
    key: hmac::Key,
}

impl device::RetrieveKeyMaterial for Keys {
    fn root_kek(&self, _: &[u8]) -> Result<OpaqueOr<hmac::Key>, Error> {
        self.trace.borrow_mut().push("root");
        Ok(self.key.clone().into())
    }

    fn kak(&self) -> Result<OpaqueOr<aes::Key>, Error> {
        panic!("unexpected shared-secret negotiation")
    }
}

struct Storage {
    trace: Trace,
    fail: bool,
    memory: Rc<RefCell<InMemorySlotManager<0>>>,
}

fn storage_error() -> Error {
    kmr_common::km_err!(SecureHwCommunicationFailed, "host fixture")
}

impl SecureDeletionSecretManager for Storage {
    fn get_or_create_factory_reset_secret(
        &mut self,
        rng: &mut dyn Rng,
    ) -> Result<SecureDeletionData, Error> {
        self.trace.borrow_mut().push("create");
        if self.fail {
            return Err(storage_error());
        }
        self.memory
            .borrow_mut()
            .get_or_create_factory_reset_secret(rng)
    }

    fn get_factory_reset_secret(&self) -> Result<SecureDeletionData, Error> {
        self.trace.borrow_mut().push("read");
        if self.fail {
            return Err(storage_error());
        }
        self.memory.borrow().get_factory_reset_secret()
    }

    fn new_secret(
        &mut self,
        _: &mut dyn Rng,
        _: SlotPurpose,
    ) -> Result<(SecureDeletionSlot, SecureDeletionData), Error> {
        panic!("unexpected per-key slot allocation")
    }

    fn get_secret(&self, _: SecureDeletionSlot) -> Result<SecureDeletionData, Error> {
        panic!("unexpected per-key slot lookup")
    }

    fn delete_secret(&mut self, _: SecureDeletionSlot) -> Result<(), Error> {
        panic!("unexpected slot deletion")
    }

    fn delete_all(&mut self) {
        panic!("unexpected reset")
    }
}

fn reference(
    keys: Keys,
    storage: impl SecureDeletionSecretManager + 'static,
    case: &str,
) -> KeyMintTa {
    let hw = HardwareInfo {
        security_level: SecurityLevel::TrustedEnvironment,
        version_number: 3,
        impl_name: "Host test",
        author_name: "Test",
        unique_id: "Test",
    };
    let rpc = RpcInfo::V3(RpcInfoV3 {
        author_name: "Test",
        unique_id: "Test",
        fused: false,
        supported_num_of_keys_in_csr: 0,
    });
    let imp = crypto::Implementation {
        rng: Box::new(BoringRng),
        clock: None,
        compare: Box::new(BoringEq),
        aes: Box::new(BoringAes),
        des: Box::new(crypto::NoOpDes),
        hmac: Box::new(BoringHmac),
        rsa: Box::new(crypto::NoOpRsa),
        ec: Box::new(crypto::NoOpEc),
        mldsa: Box::new(crypto::NoOpMlDsa),
        mlkem: Box::new(crypto::NoOpMlKem),
        ckdf: Box::new(crypto::NoOpAesCmac),
        hkdf: Box::new(BoringHmac),
        sha256: Box::new(BoringSha256),
    };
    let dev = device::Implementation {
        keys: Box::new(keys),
        sdd_mgr: Some(Box::new(storage)),
        sign_info: None,
        attest_ids: None,
        sk_wrapper: None,
        legacy_key: None,
        bootloader: Box::new(device::BootloaderDone),
        tup: Box::new(device::TrustedPresenceUnsupported),
        rpc: Box::new(device::NoOpRetrieveRpcArtifacts),
    };
    // Match the TEE dispatcher in trusty/app/keymint/ipc_manager_tee.rs.
    let mut config = Config::default();
    config.allowed_aidl_versions = vec![KeyMintHalVersion::V4, KeyMintHalVersion::V5];
    let mut ta = KeyMintTa::new_with_config(hw, rpc, imp, dev, config);
    if case != "no-boot" {
        ta.set_boot_info(BootInfo {
            verified_boot_key: vec![],
            device_boot_locked: false,
            verified_boot_state: VerifiedBootState::Unverified,
            verified_boot_hash: vec![0; 32],
            boot_patchlevel: 20260101,
        })
        .unwrap();
    }
    if case == "with-hal" {
        ta.set_hal_info(HalInfo {
            os_version: 170000,
            os_patchlevel: 202601,
            vendor_patchlevel: 20260101,
        });
        ta.set_hal_version(500).unwrap(); // Shiba's default instance uses AIDL v5.
    }
    ta
}

fn exercise<S: SecureDeletionSecretManager + 'static>(
    case: &str,
    mut storage: impl FnMut(Trace, bool) -> S,
    mut observed: impl FnMut(usize),
) -> Trace {
    let trace = Trace::default();
    let mut key = vec![0; 32];
    BoringRng.fill_bytes(&mut key);
    let keys = Keys {
        trace: trace.clone(),
        key: hmac::Key::new(key),
    };
    let mut ta = reference(keys.clone(), storage(trace.clone(), false), case);
    let (server, client) = UnixDatagram::pair().unwrap();
    server
        .set_read_timeout(Some(Duration::from_secs(3)))
        .unwrap();
    let mut child = Command::new(std::env::var_os("SHIBA_CLIENT").unwrap())
        .arg(case)
        .stdin(OwnedFd::from(client))
        .spawn()
        .unwrap();
    // Two hardware queries bracket generation and up to three Begin/Finish pairs.
    let messages = match case {
        "no-boot" | "storage-error" => 3,
        "read-error" => 6,
        _ => 9,
    };
    for i in 0..messages {
        if i == 4 {
            // Recreate both the TA and its provider before the first decrypt.
            drop(ta);
            ta = reference(keys.clone(), storage(trace.clone(), true), case);
        }
        let mut request = [0; 4096];
        let n = server.recv(&mut request).unwrap();
        let reply = split_rsp(&ta.process(&request[..n]), 4000).unwrap();
        assert_eq!(reply.len(), 1);
        assert_eq!(server.send(&reply[0]).unwrap(), reply[0].len());
        observed(i);
        if i == 0 {
            assert!(trace.borrow().is_empty());
        }
    }
    assert!(child.wait().unwrap().success());
    trace
}

#[test]
fn shiba_client() {
    for case in [
        "no-boot",
        "storage-error",
        "read-error",
        "boot-only",
        "with-hal",
    ] {
        let memory = Rc::new(RefCell::new(InMemorySlotManager::<0>::default()));
        let trace = exercise(
            case,
            |trace, restarted| Storage {
                trace,
                fail: if restarted {
                    case == "read-error"
                } else {
                    case == "storage-error"
                },
                memory: memory.clone(),
            },
            |_| {},
        );
        let expected: &[&str] = match case {
            "no-boot" => &["root"],
            "storage-error" => &["root", "create"],
            "read-error" => &["root", "create", "root", "read", "root", "read"],
            _ => &[
                "root", "create", "root", "read", "root", "read", "root", "read",
            ],
        };
        assert_eq!(&trace.borrow()[..], expected);
        println!("{case} passed {expected:?}");
    }
}
