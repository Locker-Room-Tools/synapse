"""Evidence from local language backends, independent of graph storage."""

from synapse.core.semantics.calls import CallBatch
from synapse.core.semantics.clangd import ClangPackage
from synapse.core.semantics.dart import DartPackage
from synapse.core.semantics.evidence import (
    BatchManifest,
    Binding,
    Evidence,
    Gap,
    Location,
    Role,
    Snapshot,
    bind,
)
from synapse.core.semantics.go import GoProducer
from synapse.core.semantics.java import JavacCalls, javac_version
from synapse.core.semantics.kotlin import KotlinCalls, KotlinJavaBuild, has_kotlin_declarations
from synapse.core.semantics.modules import LuaPackage
from synapse.core.semantics.php import PhpPackage
from synapse.core.semantics.pyright import PyrightCalls
from synapse.core.semantics.roslyn import RoslynCalls, RoslynPoint, UnsupportedInputs
from synapse.core.semantics.rust import RustProducer
from synapse.core.semantics.rust_calls import rust_call
from synapse.core.semantics.rust_scip import load_rust_scip, rust_location
from synapse.core.semantics.swift import SwiftPackage
from synapse.core.semantics.typescript import TypeScriptCalls

__all__ = [
    "BatchManifest",
    "Binding",
    "CallBatch",
    "ClangPackage",
    "DartPackage",
    "Evidence",
    "Gap",
    "GoProducer",
    "JavacCalls",
    "KotlinCalls",
    "KotlinJavaBuild",
    "Location",
    "LuaPackage",
    "PhpPackage",
    "PyrightCalls",
    "Role",
    "RoslynCalls",
    "RoslynPoint",
    "RustProducer",
    "Snapshot",
    "SwiftPackage",
    "TypeScriptCalls",
    "UnsupportedInputs",
    "bind",
    "has_kotlin_declarations",
    "javac_version",
    "load_rust_scip",
    "rust_call",
    "rust_location",
]
