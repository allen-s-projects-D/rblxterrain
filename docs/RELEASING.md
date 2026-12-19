# Automated releases

The repository publishes GitHub Releases from semantic-version tags. A release tag must match the version in `blender_manifest.toml`; for example, extension version `1.2.3` is released as tag `v1.2.3`.

## Cut a release

1. Update `version` in `blender_manifest.toml` and the matching `bl_info["version"]` tuple in `__init__.py`.
2. Update the installation ZIP version in `README.md`, refresh release-facing UI documentation, and add the version's summary to `CHANGELOG.md`.
3. Merge the version change to `main` and confirm the normal CI workflows pass.
4. Create and push an annotated tag from the release commit:

   ```bash
   git switch main
   git pull --ff-only origin main
   VERSION="$(grep -m1 '^version = ' blender_manifest.toml | cut -d '"' -f 2)"
   test -n "$VERSION"
   TAG="v$VERSION"
   git tag -a "$TAG" -m "RBLX Terrain Studio $VERSION"
   git push origin "$TAG"
   ```

5. The **Automated release** workflow runs the Blender Python suite and Blender smoke test on the current published stable patch releases for Blender 4.5 LTS, 5.2 LTS and 5.3 (currently 4.5.17, 5.2.5 and 5.3.0). It downloads the archives and checksum manifests from the official stable release host. It also compiles the Luau companion and builds the Rojo plugin model.
6. Once every build/test job succeeds, the workflow creates or updates the GitHub Release and attaches:
   - Blender Extension ZIP (`rblx_terrain_studio-X.Y.Z.zip`)
   - Legacy add-on ZIP (`rblx_terrain_studio_legacy-X.Y.Z.zip`)
   - Roblox Studio plugin model (`RBLXTerrainStudio.rbxm`)
   - `README.md`, `LICENSE`, and `SHA256SUMS.txt`

The workflow refuses to publish if the tag is not `vMAJOR.MINOR.PATCH` or if its version does not match the Blender extension manifest. Failed compatibility tests or a failed plugin build prevent publishing.

## Retry or publish an existing tag manually

Use **Actions → Automated release → Run workflow**. Select `main` as the workflow branch, enter an existing `vX.Y.Z` tag, and run it. The workflow uses packaging and smoke-test tooling from the selected workflow revision while checking out the supplied tag as the source tree. This lets you rebuild an older release without moving its tag. Re-running an existing release keeps the same release entry and original publication date, replaces same-named assets, removes attachments that are no longer part of the build, and verifies the uploaded SHA-256 digests and final asset list. The release entry is not deleted and recreated.

## Validation boundary

A successful release means the automated Python tests, configured Blender smoke tests, Luau compilation, and Rojo package build passed. It does not replace manual Roblox Studio playtesting, asset permission checks, physics/collision inspection, or client-streaming validation.
