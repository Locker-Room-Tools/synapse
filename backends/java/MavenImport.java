import java.nio.file.*;
import java.util.*;
import org.apache.maven.eventspy.AbstractEventSpy;
import org.apache.maven.execution.ExecutionEvent;
import org.apache.maven.plugin.PluginParameterExpressionEvaluator;
import org.codehaus.plexus.util.xml.Xpp3Dom;

public final class MavenImport extends AbstractEventSpy {
    @Override public void onEvent(Object event) throws Exception {
        if (!(event instanceof ExecutionEvent e) || e.getType() != ExecutionEvent.Type.MojoSucceeded)
            return;
        var mojo = e.getMojoExecution();
        if (!mojo.getGroupId().equals("org.apache.maven.plugins")
                || !mojo.getArtifactId().equals("maven-compiler-plugin") || !mojo.getGoal().equals("compile"))
            return;
        var dir = Path.of(System.getenv("SYNAPSE_IMPORT"));
        var record = Files.createTempFile(dir, "unit", ".txt");
        var project = e.getProject();
        var config = mojo.getConfiguration();
        var eval = new PluginParameterExpressionEvaluator(e.getSession(), mojo);
        if (!"UTF-8".equalsIgnoreCase(project.getProperties().getProperty("project.build.sourceEncoding", "UTF-8")))
            return;
        for (String key : List.of("includes", "excludes", "compilerArgs", "compilerArgument",
                "compilerArguments", "annotationProcessorPaths", "jdkToolchain", "executable",
                "annotationProcessors", "skipMain", "compilerId", "enablePreview", "encoding", "fork")) {
            Xpp3Dom item = config.getChild(key);
            if (item == null) continue;
            String value = (String) eval.evaluate(item.getValue());
            if (item.getChildCount() != 0 || (value != null && !value.isBlank()
                    && !value.equals("javac") && !value.equalsIgnoreCase("UTF-8") && !value.equals("false")))
                return;
        }
        var release = (String) eval.evaluate(config.getChild("release").getValue());
        var source = config.getChild("source");
        var output = project.getBuild().getOutputDirectory();
        var rows = new ArrayList<String>();
        rows.add(output);
        rows.add(output);
        var level = (String) eval.evaluate(source.getValue());
        rows.add(release != null ? release : level != null ? level : source.getAttribute("default-value"));
        rows.add(release != null ? "release" : "source");
        for (var entry : project.getCompileClasspathElements())
            if (!entry.equals(output)) rows.add(entry);
        rows.add("");
        for (var name : project.getCompileSourceRoots()) {
            Path root = Path.of(name);
            if (Files.isDirectory(root)) {
                try (var files = Files.walk(root)) {
                    files.filter(p -> p.toString().endsWith(".java")).forEach(p -> rows.add(p.toString()));
                }
            }
        }
        Files.write(record, rows);
    }
}
