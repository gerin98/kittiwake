import CryptoKit
import Foundation

let args = CommandLine.arguments
guard args.count == 4, let key = Data(base64Encoded: args[1]),
  let verifier = try? Curve25519.Signing.PublicKey(rawRepresentation: key),
  let signature = Data(base64Encoded: args[2]),
  let image = try? Data(contentsOf: URL(fileURLWithPath: args[3])),
  verifier.isValidSignature(signature, for: image)
else {
  fputs("The DMG signature does not match Kittiwake’s public update key.\n", stderr)
  exit(1)
}
