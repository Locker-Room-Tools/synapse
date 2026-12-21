// Decode with the generated SCIP bindings. Keep all occurrence ranges and roles.
import { fromBinary, toJson } from "@bufbuild/protobuf"
import { IndexSchema } from "@scip-code/scip"
import { readFileSync, writeFileSync } from "node:fs"

const index = fromBinary(IndexSchema, readFileSync(process.argv[2]))
writeFileSync(process.argv[3], JSON.stringify(toJson(IndexSchema, index)))
