# Descriptor bytes are opaque here: the .proto remains the only schema source.
if(NOT DEFINED PREFIX)
  set(PREFIX ubTraceSchema)
endif()
file(READ "${INPUT}" schema_hex HEX)
file(SHA256 "${INPUT}" schema_sha256)
string(REGEX REPLACE "([0-9a-f][0-9a-f])" "0x\\1," schema_bytes "${schema_hex}")
string(REGEX REPLACE "([0-9a-f][0-9a-f])" "0x\\1," hash_bytes "${schema_sha256}")
file(WRITE "${OUTPUT}" "// Generated; do not edit.\n#include <cstddef>\nnamespace utils {\nextern const unsigned char ${PREFIX}[] = {${schema_bytes}};\nextern const std::size_t ${PREFIX}Size = sizeof(${PREFIX});\nextern const unsigned char ${PREFIX}Hash[32] = {${hash_bytes}};\nextern const char ${PREFIX}HashHex[] = \"${schema_sha256}\";\n}\n")
