// SPDX-License-Identifier: GPL-2.0-only
// Included in the temporary kmr-tests library. The only backing store is a
// single synthetic file scoped to the test thread. No storage service or IPC.
extern crate alloc;
mod consts;
mod manager;

pub fn fresh_manager() -> impl kmr_common::keyblob::SecureDeletionSecretManager {
    manager::SharedSddManager::new(manager::TrustySecureDeletionSecretManager::new())
}

// A sentinel instead of choosing either of the product-specific storage ports.
const SS_PORT: () = ();

pub mod trusty_sys {
    #[derive(Debug)]
    pub enum Error {
        NotFound,
    }
}

pub mod storage {
    use super::consts::secure_deletion_secret::*;
    use std::cell::RefCell;

    #[derive(Debug)]
    pub enum Error {
        Code(super::trusty_sys::Error),
        Denied,
    }

    #[derive(Clone, Copy, Default, PartialEq)]
    pub enum Mode {
        #[default]
        ReadOnly,
        Initialize,
        DenyCommit,
        DenySession,
        DenyRead,
    }

    #[derive(Clone, Copy, Debug, PartialEq)]
    pub enum Op {
        Connect,
        OpenCreate,
        Create,
        Size,
        Read,
        Resize,
        Write,
        Commit,
    }

    #[derive(Default, Clone, zeroize::ZeroizeOnDrop)]
    struct File(Vec<u8>);

    #[derive(Default)]
    struct Store {
        mode: Mode,
        file: Option<File>,
        events: Vec<Op>,
    }

    thread_local! {
        static STORE: RefCell<Store> = RefCell::default();
    }

    pub fn reset(empty_file: bool) {
        STORE.with_borrow_mut(|store| {
            *store = Store {
                file: empty_file.then(File::default),
                ..Store::default()
            }
        });
    }

    pub fn set_mode(mode: Mode) {
        STORE.with_borrow_mut(|store| store.mode = mode);
    }

    pub fn take_events() -> Vec<Op> {
        STORE.with_borrow_mut(|store| std::mem::take(&mut store.events))
    }

    fn record(op: Op) -> Result<(), Error> {
        STORE.with_borrow_mut(|store| {
            store.events.push(op);
            match op {
                Op::Create | Op::Resize | Op::Write
                    if !matches!(store.mode, Mode::Initialize | Mode::DenyCommit) =>
                {
                    Err(Error::Denied)
                }
                Op::Commit if store.mode != Mode::Initialize => Err(Error::Denied),
                Op::Connect if store.mode == Mode::DenySession => Err(Error::Denied),
                Op::Read if store.mode == Mode::DenyRead => Err(Error::Denied),
                _ => Ok(()),
            }
        })
    }

    pub struct SecureFile;
    pub enum OpenMode {
        Create,
    }
    pub struct Session;
    pub struct Transaction<'a> {
        _session: &'a mut Session,
        pending: Option<File>,
    }

    impl Session {
        pub fn new(_: (), wait: bool) -> Result<Self, Error> {
            assert!(wait, "expected wait-on-port for the factory reset secret");
            record(Op::Connect)?;
            Ok(Session)
        }

        pub fn begin_transaction(&mut self) -> Transaction<'_> {
            Transaction {
                _session: self,
                pending: None,
            }
        }

        pub fn remove(&mut self, _: &str) -> Result<(), Error> {
            panic!("unexpected storage removal");
        }
    }

    impl Transaction<'_> {
        pub fn open_file(
            &mut self,
            name: &str,
            OpenMode::Create: OpenMode,
        ) -> Result<SecureFile, Error> {
            assert!(name == SECURE_DELETION_SECRET_FILENAME && self.pending.is_none());
            record(Op::OpenCreate)?;
            self.pending = STORE.with_borrow(|store| store.file.clone());
            if self.pending.is_none() {
                record(Op::Create)?;
                self.pending = Some(File::default());
            }
            Ok(SecureFile)
        }

        pub fn get_size(&self, _: &SecureFile) -> Result<usize, Error> {
            record(Op::Size)?;
            Ok(self.pending.as_ref().unwrap().0.len())
        }

        pub fn read_at<'a>(
            &self,
            _: &SecureFile,
            offset: usize,
            buf: &'a mut [u8],
        ) -> Result<&'a [u8], Error> {
            assert_eq!(offset, FACTORY_RESET_SECRET_POS);
            assert_eq!(buf.len(), FACTORY_RESET_SECRET_SIZE);
            record(Op::Read)?;
            buf.copy_from_slice(&self.pending.as_ref().unwrap().0[offset..offset + buf.len()]);
            Ok(buf)
        }

        pub fn set_size(&mut self, _: &mut SecureFile, size: usize) -> Result<(), Error> {
            record(Op::Resize)?;
            assert_eq!(size, BLOCK_SIZE);
            self.pending.as_mut().unwrap().0.resize(size, 0);
            Ok(())
        }

        pub fn write_at(
            &mut self,
            _: &mut SecureFile,
            offset: usize,
            buf: &[u8],
        ) -> Result<(), Error> {
            record(Op::Write)?;
            if offset == FACTORY_RESET_SECRET_POS {
                assert_eq!(buf.len(), FACTORY_RESET_SECRET_SIZE);
            } else {
                assert!(offset >= FACTORY_FIRST_SECURE_DELETION_SECRET_POS);
                assert_eq!(offset % SECRET_SIZE, 0);
                assert_eq!(buf, [0; SECRET_SIZE]);
            }
            self.pending.as_mut().unwrap().0[offset..offset + buf.len()].copy_from_slice(buf);
            Ok(())
        }

        pub fn commit(self) -> Result<(), Error> {
            record(Op::Commit)?;
            STORE.with_borrow_mut(|store| store.file = self.pending);
            Ok(())
        }
    }
}
