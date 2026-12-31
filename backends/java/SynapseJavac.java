import com.sun.source.tree.*;
import com.sun.source.util.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.nio.file.Files;
import java.util.HashMap;
import java.util.Map;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.TreeSet;
import java.util.jar.JarFile;
import javax.lang.model.element.*;
import javax.tools.*;

public final class SynapseJavac extends TreePathScanner<Void, Void> {
    private final Trees trees;
    private final DiagnosticCollector<JavaFileObject> diagnostics;

    private SynapseJavac(JavacTask task, DiagnosticCollector<JavaFileObject> diagnostics) {
        this.task = task;
        this.trees = Trees.instance(task);
        this.diagnostics = diagnostics;
    }

    private String declaration(TreePath path, Element method) {
        // The preferred diagnostic position points at the name, even after annotations.
        var messages = diagnostics.getDiagnostics();
        int before = messages.size();
        var unit = path.getCompilationUnit();
        trees.printMessage(Diagnostic.Kind.NOTE, "name", path.getLeaf(), unit);
        if (messages.size() != before + 1) throw new IllegalStateException("Missing position");
        long start = messages.get(before).getPosition();
        var name = method.getKind() == ElementKind.CONSTRUCTOR
            ? method.getEnclosingElement().getSimpleName() : method.getSimpleName();
        var positions = trees.getSourcePositions();
        if (start < positions.getStartPosition(unit, path.getLeaf())
                || start + name.length() > positions.getEndPosition(unit, path.getLeaf()))
            throw new IllegalStateException("Invalid declaration span");
        var index = Path.of(unit.getSourceFile().toUri()).getParent().getFileName();
        return index + "\t" + start + "\t" + name;
    }

    // A binary method belongs to the output javac actually loaded, even for duplicate names.
    private final JavacTask task;
    private static final Map<String, String> declarations = new HashMap<>();
    private Path output;
    private StandardJavaFileManager manager;

    private String signature(ExecutableElement method) {
        var types = task.getTypes();
        return "#" + method.getSimpleName() + types.erasure(method.asType()).toString();
    }

    @Override public Void visitMethod(MethodTree tree, Void unused) {
        if (output != null) {
            var method = trees.getElement(getCurrentPath());
            if (method instanceof ExecutableElement fn && fn.getKind() == ElementKind.METHOD) {
                var type = (TypeElement) fn.getEnclosingElement();
                var binary = task.getElements().getBinaryName(type).toString().replace('.', '/');
                declarations.put(output.resolve(binary + ".class") + signature(fn),
                    declaration(getCurrentPath(), fn));
            }
        }
        return super.visitMethod(tree, unused);
    }

    private String destination(Element method) {
        if (!(method instanceof ExecutableElement fn) || method.getKind() != ElementKind.METHOD)
            return null;
        var path = trees.getPath(fn);
        if (path != null && path.getLeaf() instanceof MethodTree) return declaration(path, fn);
        if (output == null) return null;
        var owner = (TypeElement) fn.getEnclosingElement();
        var module = task.getElements().getModuleOf(owner);
        if (module != null && !module.isUnnamed()) return null;
        try {
            var name = task.getElements().getBinaryName(owner).toString();
            // Java 8 source mode has no module. Platform classes still take precedence.
            if (module == null && manager.getJavaFileForInput(StandardLocation.PLATFORM_CLASS_PATH,
                    name, JavaFileObject.Kind.CLASS) != null) return null;
            var binary = manager.getJavaFileForInput(StandardLocation.CLASS_PATH,
                name, JavaFileObject.Kind.CLASS);
            if (binary == null || !"file".equals(binary.toUri().getScheme())) return null;
            return declarations.get(Path.of(binary.toUri()).toRealPath() + signature(fn));
        } catch (java.io.IOException error) {
            throw new java.io.UncheckedIOException(error);
        }
    }

    @Override public Void visitMethodInvocation(MethodInvocationTree call, Void unused) {
        var site = getCurrentPath();
        var owner = site;
        boolean deferred = false;
        while (owner != null && !(owner.getLeaf() instanceof MethodTree)) {
            if (owner.getLeaf() instanceof LambdaExpressionTree || owner.getLeaf() instanceof ClassTree)
                deferred = true;
            owner = owner.getParentPath();
        }
        var method = trees.getElement(site);
        var target = owner == null ? null : destination(method);
        if (target != null) {
            var flags = method.getModifiers();
            boolean fixed = !deferred && !flags.contains(Modifier.ABSTRACT)
                && (flags.contains(Modifier.STATIC) || flags.contains(Modifier.PRIVATE)
                    || flags.contains(Modifier.FINAL)
                    || method.getEnclosingElement().getModifiers().contains(Modifier.FINAL));
            var unit = site.getCompilationUnit();
            var select = call.getMethodSelect();
            var positions = trees.getSourcePositions();
            long start = positions.getEndPosition(unit, select) - method.getSimpleName().length();
            if (start < positions.getStartPosition(unit, select))
                throw new IllegalStateException("Invalid call span");
            System.out.println((fixed ? "call" : "declaration") + "\t"
                + declaration(owner, trees.getElement(owner)) + "\t" + start + "\t"
                + target);
        }
        return super.visitMethodInvocation(call, unused);
    }

    private static void checkArchive(Path path, boolean release) throws Exception {
        try (var jar = new JarFile(path.toFile(), false)) {
            var names = new HashSet<String>();
            var entries = jar.entries();
            while (entries.hasMoreElements()) {
                var name = entries.nextElement().getName();
                if (!names.add(name) || name.contains("\\") || name.startsWith("/")
                        || name.contains("//") || name.matches("(.*/)?[.]{1,2}(/.*)?"))
                    throw new IllegalArgumentException("Duplicate or invalid JAR path");
            }
            var manifest = jar.getJarEntry(JarFile.MANIFEST_NAME);
            boolean multi = manifest != null;
            if (multi) {
                if (!release || manifest.getSize() > 8192)
                    throw new IllegalArgumentException("Expected a class-only JAR");
                var attributes = new TreeSet<String>(String.CASE_INSENSITIVE_ORDER);
                try (var stream = jar.getInputStream(manifest)) {
                    var text = new String(stream.readNBytes(8193), StandardCharsets.ISO_8859_1);
                    if (text.length() > 8192 || !text.endsWith("\r\n\r\n"))
                        throw new IllegalArgumentException("Invalid JAR manifest");
                    for (var line : text.substring(0, text.length() - 4).split("\r\n", -1)) {
                        if (!line.matches("[A-Za-z0-9_-]{1,70}: [ -~]+")
                                || !attributes.add(line.substring(0, line.indexOf(':'))))
                            throw new IllegalArgumentException("Invalid JAR manifest");
                    }
                }
                var main = jar.getManifest().getMainAttributes();
                if (main.getValue("Class-Path") != null || !"1.0".equals(main.getValue("Manifest-Version"))
                        || !"true".equals(main.getValue("Multi-Release")) || !jar.isMultiRelease())
                    throw new IllegalArgumentException("Unsupported JAR manifest");
            }
            for (var name : names) {
                if (name.endsWith("/") || name.equals(JarFile.MANIFEST_NAME)) continue;
                if (name.endsWith("module-info.class")) {
                    if (multi && name.equals("META-INF/versions/9/module-info.class")) continue;
                } else if (name.regionMatches(true, 0, "META-INF/", 0, 9)) {
                    if (multi && name.matches("META-INF/versions/(?:9|[1-9][0-9]+)/.+[.]class")) continue;
                } else if (name.endsWith(".class")) continue;
                throw new IllegalArgumentException("Expected a class-only JAR");
            }
        }
    }

    private static void analyzeBuild(JavaCompiler compiler, Path model) throws Exception {
        System.out.println("synapse-javac/1\t" + Runtime.version());
        for (String line : Files.readAllLines(model)) {
            var unit = line.split("\t", -1);
            var output = Files.createDirectory(Path.of(unit[0])).toRealPath();
            var options = List.of("-proc:none", "-implicit:none", unit[1], unit[2]);
            var errors = new DiagnosticCollector<JavaFileObject>();
            try (var files = compiler.getStandardFileManager(errors, null, StandardCharsets.UTF_8)) {
                var classpath = new ArrayList<Path>();
                int index = 3;
                while (!unit[index].isEmpty()) {
                    Path entry = Path.of(unit[index++]);
                    if (entry.toString().endsWith(".jar")) {
                        try (var jar = new JarFile(entry.toFile(), false)) {
                            var manifest = jar.getManifest();
                            if (manifest != null && manifest.getMainAttributes().getValue("Class-Path") != null)
                                throw new IllegalArgumentException("Indirect JAR classpath");
                        }
                    }
                    classpath.add(entry);
                }
                files.setLocationFromPaths(StandardLocation.CLASS_PATH, classpath);
                files.setLocationFromPaths(StandardLocation.CLASS_OUTPUT, List.of(output));
                files.setLocationFromPaths(StandardLocation.SOURCE_PATH, List.of());
                var task = (JavacTask) compiler.getTask(null, files, errors, options, null,
                    files.getJavaFileObjectsFromStrings(List.of(unit).subList(index + 1, unit.length)));
                var units = task.parse();
                task.analyze();
                var visitor = new SynapseJavac(task, errors);
                visitor.output = output;
                visitor.manager = files;
                for (var source : units) visitor.scan(source, null);
                task.generate();
                for (var diagnostic : errors.getDiagnostics()) {
                    if (diagnostic.getKind() == Diagnostic.Kind.ERROR)
                        throw new IllegalArgumentException(diagnostic.getCode());
                }
            }
        }
        System.out.println("done");
    }

    public static void main(String[] args) throws Exception {
        var compiler = ToolProvider.getSystemJavaCompiler();
        if (compiler == null) throw new IllegalStateException("A full JDK is required");
        var errors = new DiagnosticCollector<JavaFileObject>();
        if (args.length == 2 && args[0].equals("--model")) {
            analyzeBuild(compiler, Path.of(args[1]));
            return;
        }
        boolean release = args.length > 0 && args[0].equals("--release");
        if (release && (args.length < 2 || !args[1].equals(Integer.toString(Runtime.version().feature()))))
            throw new IllegalArgumentException("Expected the current JDK release");
        var options = release ? List.of("-proc:none", "--release", args[1]) : List.of("-proc:none");
        System.out.println((release ? "synapse-javac/2\t" : "synapse-javac/1\t") + Runtime.version());
        int first = release ? 2 : 0;
        if (args.length == first) return;
        try (var files = compiler.getStandardFileManager(errors, null, StandardCharsets.UTF_8)) {
            // Keep the original empty argument for builds without dependencies.
            var classpath = new ArrayList<Path>();
            int firstSource = args[first].isEmpty() ? first + 1 : first;
            while (firstSource < args.length && args[firstSource].endsWith(".jar")) {
                var jar = Path.of(args[firstSource++]);
                checkArchive(jar, release);
                classpath.add(jar);
            }
            files.setLocationFromPaths(StandardLocation.CLASS_PATH, classpath);
            files.setLocationFromPaths(StandardLocation.SOURCE_PATH, List.of());
            var task = (JavacTask) compiler.getTask(null, files, errors, options, null,
                files.getJavaFileObjectsFromStrings(List.of(args).subList(firstSource, args.length)));
            var units = task.parse();
            task.analyze();
            for (var diagnostic : errors.getDiagnostics()) {
                if (diagnostic.getKind() == Diagnostic.Kind.ERROR) {
                    System.out.println("error\t" + diagnostic.getCode());
                    return;
                }
            }
            var visitor = new SynapseJavac(task, errors);
            for (var unit : units) visitor.scan(unit, null);
            System.out.println("done");
        }
    }
}
