// SPDX-License-Identifier: GPL-2.0-only
// Exercise the same C client and KeyMint TA with the pinned Trusty provider.
use kmr_tests::{
    fresh_manager,
    storage::{reset, set_mode, take_events, Mode, Op, Op::*},
};

const FILE_READ: &[Op] = &[Connect, OpenCreate, Size, Read];
const SESSION_ONLY: &[Op] = &[Connect];

fn run(case: &str, first: Mode, restarted: Mode) -> Vec<Vec<Op>> {
    run_with(case, |cold| if cold { restarted } else { first })
}

fn run_with(case: &str, boot: impl Fn(bool) -> Mode) -> Vec<Vec<Op>> {
    let mut calls = Vec::new();
    super::exercise(
        case,
        |_, cold_restart| {
            set_mode(boot(cold_restart));
            fresh_manager()
        },
        |index| {
            calls.push(take_events());
            if index == 1 {
                // End the writable control immediately after generation.
                set_mode(Mode::ReadOnly);
            }
        },
    );
    // Neither hardware query nor any Finish should access storage.
    assert!(calls.first().unwrap().is_empty() && calls.last().unwrap().is_empty());
    for i in (3..calls.len()).step_by(2) {
        assert!(calls[i].is_empty());
    }
    calls
}

fn initialize() {
    reset(false);
    let calls = run("boot-only", Mode::Initialize, Mode::ReadOnly);
    let init = &calls[1];
    assert!(init.starts_with(&[Connect, OpenCreate, Create, Size, Resize, Write]));
    assert_eq!(init.last(), Some(&Commit));
    assert!(init[6..init.len() - 1].iter().all(|op| *op == Write));
    assert_eq!(calls[2], SESSION_ONLY);
    assert_eq!(calls[4], FILE_READ);
    assert_eq!(calls[6], SESSION_ONLY);
}

#[test]
fn initialized_read_only() {
    initialize();
    for case in ["boot-only", "with-hal"] {
        let calls = run(case, Mode::ReadOnly, Mode::ReadOnly);
        assert_eq!(calls[1], FILE_READ);
        assert_eq!(calls[2], SESSION_ONLY);
        assert_eq!(calls[4], FILE_READ);
        assert_eq!(calls[6], SESSION_ONLY);
        println!("Trusty provider {case} read-only passed {calls:?}");
    }
}

#[test]
fn unavailable_on_generation() {
    reset(false);
    let calls = run("storage-error", Mode::DenySession, Mode::ReadOnly);
    assert_eq!(calls[1], [Connect]);
    let calls = run("storage-error", Mode::ReadOnly, Mode::ReadOnly);
    assert_eq!(calls[1], [Connect, OpenCreate, Create]);
    reset(true);
    let calls = run("storage-error", Mode::ReadOnly, Mode::ReadOnly);
    assert_eq!(calls[1], [Connect, OpenCreate, Size, Resize]);
    println!("Trusty provider unavailable session, missing file and empty file returned -49");
}

#[test]
fn refused_initialization_commit() {
    for empty in [false, true] {
        reset(empty);
        let mut expected = vec![Connect, OpenCreate];
        if !empty {
            expected.push(Create);
        }
        expected.extend([Size, Resize]);
        // One 32-byte write followed by thirty 16-byte writes.
        expected.extend([Write; 31]);
        expected.push(Commit);
        for _ in 0..2 {
            let calls = run("storage-error", Mode::DenyCommit, Mode::ReadOnly);
            // A fresh manager must encounter the same uninitialized state.
            assert_eq!(calls[1], expected);
        }
    }
    println!("Trusty provider refused commit returned -49 twice for missing and empty files");
}

#[test]
fn unavailable_on_reopen() {
    initialize();
    for (mode, expected) in [
        (Mode::DenySession, SESSION_ONLY),
        (Mode::DenyRead, FILE_READ),
    ] {
        let calls = run("read-error", Mode::ReadOnly, mode);
        assert_eq!(calls[1], FILE_READ);
        assert_eq!(calls[2], SESSION_ONLY);
        assert_eq!(calls[4], expected);
        println!("Trusty provider cold reopen {expected:?} returned -49");
    }
}
