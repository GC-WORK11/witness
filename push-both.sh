#!/bin/bash
# push current detached HEAD to both master and main — the repo's default branch is main
# (judges clone main) while Render deploys track master. both must carry all content.
cd ~/witness-chain/pubtree
git push origin HEAD:master "$@" && git push origin HEAD:main "$@" && echo "both branches updated"
