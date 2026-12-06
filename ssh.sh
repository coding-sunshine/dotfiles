#!/bin/sh

echo "Generating a new SSH key for GitHub..."

# Generating a new SSH key
# https://docs.github.com/en/github/authenticating-to-github/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent#generating-a-new-ssh-key
ssh-keygen -t ed25519 -C $1 -f ~/.ssh/id_ed25519

# Adding your SSH key to the ssh-agent
# https://docs.github.com/en/github/authenticating-to-github/generating-a-new-ssh-key-and-adding-it-to-the-ssh-agent#adding-your-ssh-key-to-the-ssh-agent
eval "$(ssh-agent -s)"

mkdir -p ~/.ssh && chmod 700 ~/.ssh
printf 'Host *\n  AddKeysToAgent yes\n  UseKeychain yes\n  IdentitiesOnly yes\n  IdentityFile ~/.ssh/id_ed25519\n' > ~/.ssh/config
chmod 600 ~/.ssh/config

ssh-add --apple-use-keychain ~/.ssh/id_ed25519

# .gitconfig signs commits with this key (gpg.format = ssh) and verifies them
# against ~/.ssh/allowed_signers. Without the file, `git log --show-signature`
# errors on every commit.
signer="$(git config --global user.email || echo "$1")"
grep -qsF "$(cut -d' ' -f2 ~/.ssh/id_ed25519.pub)" ~/.ssh/allowed_signers \
  || echo "$signer $(cut -d' ' -f1,2 ~/.ssh/id_ed25519.pub)" >> ~/.ssh/allowed_signers
echo "also add the same key on GitHub a second time as a *signing* key"

# Adding your SSH key to your GitHub account
# https://docs.github.com/en/github/authenticating-to-github/adding-a-new-ssh-key-to-your-github-account
echo "run 'pbcopy < ~/.ssh/id_ed25519.pub' and paste that into GitHub"
