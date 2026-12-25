import com.sun.source.tree.*;
import com.sun.source.util.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.jar.JarFile;
import javax.lang.model.element.*;
import javax.tools.*;

public final class SynapseJavac extends TreePathScanner<Void, Void> {
    private final Trees trees;
    private final DiagnosticCollector<JavaFileObject> diagnostics;

    private SynapseJavac(JavacTask task, DiagnosticCollector<JavaFileObject> diagnostics) {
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
        var target = method == null ? null : trees.getPath(method);
        if (owner != null && target != null && target.getLeaf() instanceof MethodTree
                && method.getKind() == ElementKind.METHOD) {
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
                + declaration(target, method));
        }
        return super.visitMethodInvocation(call, unused);
    }

    public static void main(String[] args) throws Exception {
        var compiler = ToolProvider.getSystemJavaCompiler();
        if (compiler == null) throw new IllegalStateException("A full JDK is required");
        var errors = new DiagnosticCollector<JavaFileObject>();
        System.out.println("synapse-javac/1\t" + Runtime.version());
        if (args.length == 0) return;
        try (var files = compiler.getStandardFileManager(errors, null, StandardCharsets.UTF_8)) {
            // Keep the original empty argument for builds without dependencies.
            var classpath = new ArrayList<Path>();
            int firstSource = args[0].isEmpty() ? 1 : 0;
            while (firstSource < args.length && args[firstSource].endsWith(".jar")) {
                var jar = Path.of(args[firstSource++]);
                try (var input = new JarFile(jar.toFile())) {
                    if (input.stream().anyMatch(e -> !e.isDirectory() && !e.getName().endsWith(".class")))
                        throw new IllegalArgumentException("Expected a class-only JAR");
                }
                classpath.add(jar);
            }
            files.setLocationFromPaths(StandardLocation.CLASS_PATH, classpath);
            files.setLocationFromPaths(StandardLocation.SOURCE_PATH, List.of());
            var task = (JavacTask) compiler.getTask(null, files, errors, List.of("-proc:none"), null,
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
