// SPDX-License-Identifier: GPL-2.0-only
// Included when both pinned Trusty sources are present. Run a fresh C
// storage startup model at each TA creation. Only port availability crosses
// this boundary. The file and all KeyMint operations stay in the Rust fixture.
fn start_storage(policy: &str, scenario: &str) -> Mode {
    let models = std::path::Path::new(env!("SHIBA_TP_MODELS"));
    // The standalone simulator has a fixed capacity of 32,768 blocks.
    let mut command = if scenario == "three" || scenario.starts_with("io-") {
        let mut runner = std::process::Command::new("python3");
        runner
            .arg("-B")
            .arg(models.join("simulator.py"))
            .args(["--startup", policy]);
        runner
    } else {
        std::process::Command::new(models.join(policy))
    };
    let result = command.arg(scenario).output().unwrap();
    assert!(result.status.success(), "{result:?}");
    match result.stdout.as_slice() {
        b"TP\n" => Mode::ReadOnly,
        b"unavailable\n" => Mode::DenySession,
        _ => panic!("unexpected storage startup result {result:?}"),
    }
}

#[test]
fn discovery_and_cold_reopen() {
    // Only the separate synthetic seed control permits writes.
    initialize();
    for scenario in ["small", "four", "three", "one"] {
        let calls = run_with("boot-only", |_| start_storage("deferred", scenario));
        assert_eq!(calls[1], FILE_READ);
        assert_eq!(calls[2], SESSION_ONLY);
        assert_eq!(calls[4], FILE_READ);
        assert_eq!(calls[6], SESSION_ONLY);

        let calls = run_with("storage-error", |_| start_storage("early", scenario));
        assert_eq!(calls[1], SESSION_ONLY);
    }
    println!(
        "Trusty provider passed discovery and cold reopen at four capacities with deferred TDP"
    );
}

#[test]
fn registered_port_needs_existing_file() {
    for empty in [false, true] {
        reset(empty);
        let calls = run_with("storage-error", |_| start_storage("deferred", "three"));
        if empty {
            assert_eq!(calls[1], [Connect, OpenCreate, Size, Resize]);
        } else {
            assert_eq!(calls[1], [Connect, OpenCreate, Create]);
        }
    }
}

#[test]
fn discovery_failure() {
    initialize();
    for scenario in [
        "bounded",
        "io-first",
        "io-after-miss",
        "io-after-hit",
        "queue",
    ] {
        let calls = run_with("storage-error", |_| start_storage("deferred", scenario));
        assert_eq!(calls[1], SESSION_ONLY);
        let calls = run_with("read-error", |cold| {
            start_storage("deferred", if cold { scenario } else { "three" })
        });
        assert_eq!(calls[1], FILE_READ);
        assert_eq!(calls[4], SESSION_ONLY);
    }
    println!("Trusty provider refused generation and cold reopen on discovery failure");
}
