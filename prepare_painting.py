import hashlib
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory, mkstemp

from azlassets import config
from azlassets.classes import Client, HashRow, VersionType

from extract import get_extraction_bundles, get_updated_files
from utility.painting_map import PaintingMap

OBB_REPOSITORY = "https://github.com/Fernando2603/AzurLaneOBB.git"


def checkout_sparse_obb(assets: dict[str, HashRow], destination: Path) -> None:
  with TemporaryDirectory(prefix=".azurlaneobb-", dir=Path.cwd()) as temporary:
    repository = Path(temporary, "repository")
    subprocess.run(
      [
        "git",
        "clone",
        "--depth=1",
        "--filter=blob:none",
        "--no-checkout",
        OBB_REPOSITORY,
        repository.as_posix(),
      ],
      check=True,
    )

    patterns = "".join(f"/EN/AssetBundles/{path}\n" for path in sorted(assets))
    subprocess.run(
      [
        "git",
        "-C",
        repository.as_posix(),
        "sparse-checkout",
        "set",
        "--no-cone",
        "--stdin",
      ],
      input=patterns,
      text=True,
      check=True,
    )
    subprocess.run(
      ["git", "-C", repository.as_posix(), "checkout", "--detach", "HEAD"],
      check=True,
    )

    for path, hashrow in assets.items():
      source = Path(repository, "EN", "AssetBundles", path)
      if not source.is_file():
        raise FileNotFoundError(f"OBB sparse checkout did not contain {source.as_posix()}")

      if source.stat().st_size != hashrow.size:
        raise ValueError(f"Received asset {path} has wrong size.")

      with source.open("rb") as file:
        if hashlib.file_digest(file, "md5").hexdigest() != hashrow.md5hash:
          raise ValueError(f"Received asset {path} has wrong hash.")

      destination_path = Path(destination, path)
      destination_path.parent.mkdir(parents=True, exist_ok=True)
      descriptor, temporary_path = mkstemp(
        prefix=f".{destination_path.name}.",
        dir=destination_path.parent,
      )
      os.close(descriptor)
      Path(temporary_path).unlink()

      try:
        os.link(source, temporary_path)
        os.replace(temporary_path, destination_path)
      finally:
        Path(temporary_path).unlink(missing_ok=True)


def prepare(client: Client) -> None:
  userconfig = config.load_user_config()
  client_directory = Path(userconfig.asset_directory, client.name)
  painting_map = PaintingMap(client=client, userconfig=userconfig)
  updated_files = get_updated_files(client_directory)

  required_paintings = {
    file.inner
    for file in updated_files[VersionType.PAINTING]
    if file.inner in painting_map.linker
  }
  required_paintings.update(
    bundlepath.inner
    for bundlepath in get_extraction_bundles(updated_files, userconfig)
    if bundlepath.inner.startswith("painting/")
  )

  required_assets = painting_map.get_missing_obb_dependencies(required_paintings)
  if not required_assets:
    print("All required OBB painting dependencies are already available.")
    return

  destination = Path(client_directory, "AssetBundles")
  checkout_sparse_obb(required_assets, destination)
  print(f"Prepared {len(required_assets)} OBB painting dependencies.")


if __name__ == "__main__":
  prepare(Client.EN)
