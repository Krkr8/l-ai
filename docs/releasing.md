# Releasing

For maintainers. Versions follow [Semantic Versioning](https://semver.org/).

## Make a release

1. Write what is new in `CHANGELOG.md`: put a heading with the version and the date under `## [Unreleased]`, and update the links at the end of the file.
2. Set the version everywhere:

   ```sh
   node scripts/version.mjs 1.2.3
   ```

3. Run `npm run check`, commit, and push to `main`.
4. Tag that commit and push the tag:

   ```sh
   git tag v1.2.3
   git push origin v1.2.3
   ```

The workflow **Release** then runs every check, builds the installers, tries them on clean systems and makes a **draft** of the release. It takes about half an hour. A draft can only be seen by maintainers.

5. Open the draft, read it, download the files and try them.
6. Click **Publish release**. From then on, every installed L-Ai finds the new version within a day. The workflow **Phone page** puts the page for phones of this version on GitHub Pages, beside those of the versions before.

If something is wrong, delete the draft and the tag, fix it, and start again. Never change the files of a published release; make a new version instead.

## What is in a release

| File                    | For                                                                  |
| ----------------------- | -------------------------------------------------------------------- |
| `L-Ai_…_x64-setup.exe`  | Windows                                                              |
| `L-Ai_…_amd64.AppImage` | Every Linux                                                          |
| `L-Ai_…_amd64.deb`      | Ubuntu and Debian                                                    |
| `L-Ai_…_phone.tar.gz`   | The page that a phone opens for this version                         |
| `latest.json`           | What installed copies ask for: the newest version and its signatures |
| `SHA256SUMS`            | Checksums, to check a download                                       |

To try the phone with a version that isn't published, run the workflow **Phone page** by hand: it adds the page of the branch it runs on.

`scripts/release.mjs` puts them together from the packages of the workflow **Package**. To try it without making a release, take the number of a finished run of that workflow:

```sh
gh run download 1234567890 --dir packages
gh run download 1234567891 --name phone --dir packages # of the workflow Check, for the same commit
node scripts/release.mjs packages release
```

## The key for updates

An installed L-Ai accepts only versions that are signed with one key. Its public half is in `desktop/tauri.conf.json`. The private half and its password are secrets of the repository on GitHub: `TAURI_SIGNING_PRIVATE_KEY` and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`.

Keep a copy in a safe place outside of GitHub. Without the key, installed copies can't be updated any more, and everybody has to install the next version by hand. If somebody else gets hold of it, they can sign versions that L-Ai accepts.

This key has nothing to do with the warning of Windows. That would need a certificate from a company that Windows trusts.
