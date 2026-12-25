import com.sun.source.util.JavacTask;
import com.sun.source.util.Trees;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;
import javax.lang.model.element.*;
import javax.lang.model.type.TypeKind;
import javax.tools.*;

// Compile the sole source and export names from that same javac task.
public final class KotlinDeclarations {
    public static void main(String[] args) throws Exception {
        var compiler = ToolProvider.getSystemJavaCompiler();
        var errors = new DiagnosticCollector<JavaFileObject>();
        try (var files = compiler.getStandardFileManager(errors, null, StandardCharsets.UTF_8)) {
            var out = Path.of(args[1]);
            files.setLocationFromPaths(StandardLocation.CLASS_PATH, List.of());
            files.setLocationFromPaths(StandardLocation.SOURCE_PATH, List.of());
            files.setLocationFromPaths(StandardLocation.CLASS_OUTPUT, List.of(out));
            var task = (JavacTask) compiler.getTask(null, files, errors,
                List.of("-proc:none", "-g:none"), null, files.getJavaFileObjects(args[0]));
            var trees = Trees.instance(task);
            var types = task.analyze().iterator();
            var owner = (TypeElement) types.next();
            if (types.hasNext() || owner.getKind() != ElementKind.CLASS)
                throw new IllegalArgumentException("Expected one Java class");
            System.out.println(owner.getQualifiedName());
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
            task.generate();
            if (errors.getDiagnostics().stream().anyMatch(d -> d.getKind() == Diagnostic.Kind.ERROR))
                throw new IllegalArgumentException("Java compilation failed");
        }
    }
}
