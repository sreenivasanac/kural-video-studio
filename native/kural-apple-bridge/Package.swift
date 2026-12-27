// swift-tools-version: 6.2
import PackageDescription

let package = Package(
    name: "kural-apple-bridge",
    platforms: [
        .macOS(.v26),
    ],
    products: [
        .library(name: "KuralAppleBridgeCore", targets: ["KuralAppleBridgeCore"]),
        .executable(name: "kural-apple-bridge", targets: ["KuralAppleBridge"]),
    ],
    targets: [
        .target(
            name: "KuralAppleBridgeCore",
            path: "Sources/KuralAppleBridgeCore"
        ),
        .executableTarget(
            name: "KuralAppleBridge",
            dependencies: ["KuralAppleBridgeCore"],
            path: "Sources/KuralAppleBridge"
        ),
        .testTarget(
            name: "KuralAppleBridgeTests",
            dependencies: ["KuralAppleBridgeCore"],
            path: "Tests/KuralAppleBridgeTests"
        ),
    ]
)
