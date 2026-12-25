import com.sun.source.util.JavacTask;
import com.sun.source.util.Trees;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import javax.lang.model.element.*;
import javax.lang.model.type.TypeKind;
import javax.tools.*;

// Compile the approved source set and export names from that same javac task.
public final class KotlinDeclarations {
    public static void main(String[] args) throws Exception {
        var compiler = ToolProvider.getSystemJavaCompiler();
        var errors = new DiagnosticCollector<JavaFileObject>();
        try (var files = compiler.getStandardFileManager(errors, null, StandardCharsets.UTF_8)) {
            var out = Path.of(args[args.length - 1]);
            var inputs = List.of(args).subList(0, args.length - 1);
            int separator = inputs.indexOf("--");
            var sources = inputs.subList(separator + 1, inputs.size());
            var options = new ArrayList<>(List.of("-proc:none", "-g:none"));
            if (sources.get(0).equals("--release")) {
                options.add("--release");
                options.add(Integer.toString(Integer.parseInt(sources.get(1))));
                sources = sources.subList(2, sources.size());
                if (sources.get(0).equals("-parameters")) {
                    options.add("-parameters");
                    sources = sources.subList(1, sources.size());
                }
            }
            var dependencies = inputs.stream().limit(separator < 0 ? 0 : separator)
                .map(Path::of).toList();
            files.setLocationFromPaths(StandardLocation.CLASS_PATH, dependencies);
            files.setLocationFromPaths(StandardLocation.SOURCE_PATH, List.of());
            files.setLocationFromPaths(StandardLocation.CLASS_OUTPUT, List.of(out));
            var task = (JavacTask) compiler.getTask(null, files, errors,
                options, null, files.getJavaFileObjectsFromStrings(sources));
            var trees = Trees.instance(task);
            var remaining = new HashSet<>(sources);
            for (var element : task.analyze()) {
                if (!(element instanceof TypeElement owner) || owner.getKind() != ElementKind.CLASS)
                    throw new IllegalArgumentException("Expected Java classes");
                var unit = trees.getPath(owner).getCompilationUnit();
                var source = Path.of(unit.getSourceFile().toUri()).toString();
                if (!remaining.remove(source))
                    throw new IllegalArgumentException("Unexpected or duplicate Java source");
                if (sources.size() > 1)
                    System.out.print("class\t" + source + "\t");
                System.out.println(owner.getQualifiedName());
                methods(owner, trees, errors);
            }
            if (!remaining.isEmpty()) throw new IllegalArgumentException("Missing Java class");
            task.generate();
            if (errors.getDiagnostics().stream().anyMatch(d -> d.getKind() == Diagnostic.Kind.ERROR))
                throw new IllegalArgumentException("Java compilation failed");
        }
    }

    private static void methods(TypeElement owner, Trees trees, DiagnosticCollector<JavaFileObject> errors) {
        for (var member : owner.getEnclosedElements()) {
            if (member.getKind() != ElementKind.METHOD) continue;
            var method = (ExecutableElement) member;
            // Reject competing primitive, generic and instance overloads.
            var params = method.getParameters();
            if (!method.getModifiers().contains(Modifier.STATIC)
                    || !method.getTypeParameters().isEmpty() || params.size() != 1
                    || method.getReturnType().getKind() != TypeKind.INT)
                throw new IllegalArgumentException("Unsupported Java signature");
            String kind = switch (params.get(0).asType().toString()) {
                case "java.lang.String" -> "kotlin.String";
                case "java.lang.Integer" -> "kotlin.Int";
                default -> throw new IllegalArgumentException("Unsupported parameter");
            };
            var path = trees.getPath(method);
            int before = errors.getDiagnostics().size();
            trees.printMessage(Diagnostic.Kind.NOTE, "name", path.getLeaf(), path.getCompilationUnit());
            var messages = errors.getDiagnostics();
            if (messages.size() != before + 1) throw new IllegalStateException("Missing position");
            System.out.println(method.getSimpleName() + "\t" + kind + "\t" + messages.get(before).getPosition());
        }
    }
}
