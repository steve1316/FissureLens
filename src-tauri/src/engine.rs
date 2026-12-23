//! Unpacks the Python part, which is inside the exe. This happens once per version.
//!
//! Only a build with the `packed` feature has it, see `tools/build.py`.

use std::fs;
use std::io::{Cursor, Error, Result};
use std::path::{Path, PathBuf};

use zip::ZipArchive;

/// The packed sidecar, and a name that is different for every build.
const PACK: &[u8] = include_bytes!(env!("FISSURELENS_PACK"));
const PACK_ID: &str = env!("FISSURELENS_PACK_ID");
/// The sidecar's program.
const PROGRAM: &str = "fissurelens-api.exe";
/// An empty file that is written last. A folder without it was cut off.
const COMPLETE: &str = "complete";

/// Get the sidecar's program, and unpack it first when this version has not run here yet.
pub fn unpack() -> Result<PathBuf> {
    let home = crate::data_dir()?.join("app");
    let folder = home.join(PACK_ID);
    let program = folder.join(PROGRAM);
    // An antivirus program can take the program away later. Unpacking again is worth a try then.
    if !folder.join(COMPLETE).is_file() || !program.is_file() {
        remove(&folder)?;
        ZipArchive::new(Cursor::new(PACK))
            .and_then(|mut pack| pack.extract(&folder))
            .map_err(Error::other)?;
        fs::write(folder.join(COMPLETE), "")?;
    }
    remove_others(&home);
    Ok(program)
}

/// Take the mark off this version's folder, so the next start unpacks it again.
pub fn distrust() -> Result<()> {
    fs::remove_file(crate::data_dir()?.join("app").join(PACK_ID).join(COMPLETE))
}

/// Delete an unpacked folder. The mark goes first, so a folder that is only half gone never counts as complete.
fn remove(folder: &Path) -> Result<()> {
    if !folder.exists() {
        return Ok(());
    }
    let mark = folder.join(COMPLETE);
    if mark.exists() {
        fs::remove_file(mark)?;
    }
    fs::remove_dir_all(folder)
}

/// Delete what other versions unpacked. A file that is still in use stays until the next start.
fn remove_others(home: &Path) {
    for entry in fs::read_dir(home).into_iter().flatten().flatten() {
        if entry.file_name() != PACK_ID
            && let Err(error) = remove(&entry.path())
        {
            eprintln!("An old version could not be deleted: {error}");
        }
    }
}
