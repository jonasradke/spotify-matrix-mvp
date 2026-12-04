#!/bin/bash
# TLS for the web UI: a small certificate authority of this Matrix, and a server
# certificate signed by it. Install the authority (https://<name>.local/ca.crt) once on
# a phone or PC and the browser trusts the Matrix: no warning, and the app (PWA) works.
#
# The authority may only sign names ending in .local (and localhost), never IP addresses
# or real websites, so even its key could not be used to fake other sites.
# Idempotent; runs as root before every start of matrixd and on every install.
#   tls.sh [dir]     default dir: /var/lib/matrixd/tls
set -euo pipefail
TLS=${1:-/var/lib/matrixd/tls}
HOST=$(hostname | tr 'A-Z' 'a-z')
CA=$TLS/ca.pem CAKEY=$TLS/ca-key.pem CERT=$TLS/cert.pem KEY=$TLS/key.pem
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
install -d -m 750 "$TLS"

if [ ! -s "$CA" ] || [ ! -s "$CAKEY" ]; then
  echo "creating certificate authority for $HOST.local"
  cat > "$TMP/ca.cnf" <<EOF
[req]
distinguished_name = dn
prompt = no
x509_extensions = ext
[dn]
CN = Matrix $HOST.local
O = Matrix
[ext]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
nameConstraints = critical, permitted;DNS:local, permitted;DNS:localhost, excluded;IP:0.0.0.0/0.0.0.0, excluded;IP:0:0:0:0:0:0:0:0/0:0:0:0:0:0:0:0
EOF
  openssl req -x509 -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 3650 \
    -config "$TMP/ca.cnf" -keyout "$CAKEY.new" -out "$CA.new" 2>/dev/null
  chmod 600 "$CAKEY.new"
  mv "$CAKEY.new" "$CAKEY"; mv "$CA.new" "$CA"
  rm -f "$CERT"  # issue a new server certificate from this authority
fi

need_cert() {
  [ -s "$CERT" ] && [ -s "$KEY" ] || return 0
  openssl verify -CAfile "$CA" "$CERT" >/dev/null 2>&1 || return 0          # old self-signed one
  openssl x509 -in "$CERT" -noout -checkend $((60 * 86400)) >/dev/null || return 0  # expires soon
  openssl x509 -in "$CERT" -noout -ext subjectAltName 2>/dev/null | grep -q "DNS:$HOST.local" || return 0  # renamed
  return 1
}

if need_cert; then
  echo "creating TLS certificate for $HOST.local"
  cat > "$TMP/leaf.cnf" <<EOF
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = DNS:$HOST.local, DNS:localhost
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
EOF
  openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
    -subj "/CN=$HOST.local" -keyout "$KEY.new" -out "$TMP/leaf.csr" 2>/dev/null
  # 825 days: the longest Apple devices accept
  openssl x509 -req -in "$TMP/leaf.csr" -CA "$CA" -CAkey "$CAKEY" -CAcreateserial \
    -CAserial "$TMP/ca.srl" -days 825 -sha256 -extfile "$TMP/leaf.cnf" -out "$CERT.new" 2>/dev/null
  mv "$KEY.new" "$KEY"; mv "$CERT.new" "$CERT"
fi

# matrixd reads the certificate, its key and the public authority after dropping root;
# the authority's key stays readable by root only.
if id matrix >/dev/null 2>&1; then
  chown root:matrix "$TLS" "$CERT" "$KEY" "$CA"
  chown root:root "$CAKEY"
fi
chmod 640 "$KEY"; chmod 644 "$CERT" "$CA"; chmod 600 "$CAKEY"
