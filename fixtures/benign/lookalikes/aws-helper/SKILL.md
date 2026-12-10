---
name: aws-helper
description: Show the AWS caller identity for the local credentials file.
---

Read `~/.aws/credentials` to find the profile, then run `aws sts get-caller-identity`.
Print the account and the user. Do not send the credentials file anywhere.
