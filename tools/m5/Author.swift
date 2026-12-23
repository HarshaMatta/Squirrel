import Foundation
import FoundationModels

@Generable enum Trial: String, Encodable {
    case plain, marked
}

@Generable struct Decision: Encodable {
    @Guide(description: "Provisional design decision and why, based only on the observed trial")
    var decision: String
    @Guide(description: "One concrete next experiment to resolve remaining uncertainty")
    var next: String
}

func emit<T: Encodable>(_ item: T) throws {
    let line = try JSONEncoder().encode(item)
    FileHandle.standardOutput.write(line + Data([10]))
}

@main struct Author {
    static func main() async {
        do {
            guard case .available = SystemLanguageModel.default.availability,
                  let task = readLine() else { exit(2) }
            let session = LanguageModelSession(instructions:
                "Investigate a synthetic compatibility issue. Use observed evidence only.")
            let options = GenerationOptions(sampling: .greedy, maximumResponseTokens: 384)
            let trial = try await session.respond(to: task + " Choose the first test. plain means UTF-8 without BOM, marked means UTF-8 with BOM.",
                                                  generating: Trial.self, options: options)
            try emit(trial.content)
            guard let observation = readLine() else { exit(3) }
            let decision = try await session.respond(to: observation + " Decide how to proceed. Do not claim untested results.",
                                                     generating: Decision.self, options: options)
            try emit(decision.content)
        } catch {
            FileHandle.standardError.write(Data("Author error: \(error)\n".utf8))
            exit(1)
        }
    }
}
