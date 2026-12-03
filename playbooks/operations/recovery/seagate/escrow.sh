#!/bin/bash
set -euo pipefail
umask 077
dir=/etc/soyspray-seagate-escrow
install -d -m 0700 -o root -g root "$dir"
cd "$dir"
exec 9>.lock
flock 9
case "${1:?}" in
  public)
    if [[ ! -e recipient.key ]]; then
      [[ ! -e seed.oaep.b64 ]]
      tmp=$(mktemp .recipient.XXXXXXXX)
      trap 'rm -f -- "$tmp"' EXIT
      openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$tmp" 2>/dev/null
      ln -- "$tmp" recipient.key
    fi
    [[ -f recipient.key && ! -L recipient.key && "$(stat -c %a:%u recipient.key)" == 600:0 ]]
    openssl pkey -in recipient.key -pubout
    ;;
  verify)
    base64 -d seed.oaep.b64 | openssl pkeyutl -decrypt -inkey recipient.key \
      -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 | sha256sum | cut -c1-64
    ;;
  *) exit 2 ;;
esac
