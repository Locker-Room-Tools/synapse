#!/bin/sh
# Build in a fresh host-owned directory using an explicitly selected toolchain.
set -eu
: "${JDK_BIN:?}" "${KOTLIN_HOME:?}" "${1:?expected a new output directory}"
src=$(dirname "$0")
mkdir "$1"
lib="$KOTLIN_HOME/lib"
"$JDK_BIN/java" -cp "$lib/*" org.jetbrains.kotlin.cli.jvm.K2JVMCompiler \
  -kotlin-home "$KOTLIN_HOME" -no-stdlib -no-reflect \
  -classpath "$lib/kotlin-compiler.jar:$lib/kotlin-stdlib.jar" \
  -d "$1/classes" "$src/SynapseKotlin.kt"
"$JDK_BIN/javac" -proc:none -d "$1/classes" "$src/KotlinDeclarations.java"
mkdir -p "$1/classes/META-INF/services"
echo 2 > "$1/classes/META-INF/synapse-kotlin-declarations"
echo SynapseKotlin > "$1/classes/META-INF/services/org.jetbrains.kotlin.compiler.plugin.CompilerPluginRegistrar"
"$JDK_BIN/jar" cf "$1/synapse-kotlin.jar" -C "$1/classes" .
