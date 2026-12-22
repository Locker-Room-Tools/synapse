using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Build.Locator;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.FindSymbols;
using Microsoft.CodeAnalysis.MSBuild;

const string protocol = "synapse-roslyn/2";
var provider = typeof(CSharpCompilation).Assembly.FullName;
if (args is ["--info"])
{
    if (!MSBuildLocator.QueryVisualStudioInstances().Any())
        throw new InvalidOperationException("No local SDK");
    Console.WriteLine(JsonSerializer.Serialize(new { protocol, provider }));
    return;
}
if (args is ["--version"])
{
    Console.WriteLine(provider);
    return;
}

using var request = JsonDocument.Parse(Console.OpenStandardInput());
var input = request.RootElement;
var root = Path.GetFullPath(input.GetProperty("root").GetString()!);
var options = input.GetProperty("build");
var project = options.GetProperty("project").GetString()!;
var configuration = options.GetProperty("configuration").GetString()!;
var framework = options.GetProperty("framework").GetString()!;
var managed = input.TryGetProperty("managed", out var flag) && flag.GetBoolean();
if (managed)
{
    Environment.SetEnvironmentVariable("DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE", "1");
    Environment.SetEnvironmentVariable("DOTNET_CLI_TELEMETRY_OPTOUT", "1");
    Environment.SetEnvironmentVariable("MSBUILDDISABLENODEREUSE", "1");
}
string? LocalPath(string path)
{
    var name = Path.GetRelativePath(root, path).Replace(Path.DirectorySeparatorChar, '/');
    return name == ".." || name.StartsWith("../", StringComparison.Ordinal) || Path.IsPathRooted(name)
        ? null : name;
}
string Relative(string path) => LocalPath(path) ?? throw new InvalidDataException("Input outside workspace");

// Only a single literal path with ordinary relative components is in scope.
static bool Unverified(string? condition, string directory, string importDirectory)
{
    if (condition is null || !condition.Contains("Exists", StringComparison.OrdinalIgnoreCase))
        return false;
    var match = System.Text.RegularExpressions.Regex.Match(condition,
        @"\A\s*!?\s*(?i:Exists)\s*\(\s*'(?<local>\$\(MSBuildThisFileDirectory\))?(?<path>([a-zA-Z0-9_-][a-zA-Z0-9_.-]*/)*[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)'\s*\)\s*\z",
        System.Text.RegularExpressions.RegexOptions.NonBacktracking);
    if (!match.Success)
        return true;
    if (match.Groups["local"].Success)
        directory = importDirectory;
    foreach (var component in match.Groups["path"].Value.Split('/'))
    {
        directory = Path.Combine(directory, component);
        if (new FileInfo(directory).LinkTarget is not null)
            return true;
    }
    return false;
}

MSBuildLocator.RegisterDefaults();
try
{
    Console.WriteLine(JsonSerializer.Serialize(await EvaluateAsync()));
}
catch (Exception error) when (error is IOException or InvalidDataException or JsonException or KeyNotFoundException or
                              UnauthorizedAccessException or InvalidOperationException or ArgumentException)
{
    Console.WriteLine(JsonSerializer.Serialize(new { gap = error.GetType().Name }));
}

async Task<object> EvaluateAsync()
{
    var properties = new Dictionary<string, string>
    {
        ["Configuration"] = configuration,
        ["RestoreSources"] = root,
        ["NuGetAudit"] = "false"
    };
    // Managed selection must confirm the evaluated framework without overriding it.
    if (!managed)
        properties["TargetFramework"] = framework;
    using var workspace = MSBuildWorkspace.Create(properties);
    workspace.SkipUnrecognizedProjects = false;
    var entryPath = Path.GetFullPath(project, root);
    if (Relative(entryPath) != project)
        throw new InvalidDataException("Invalid entry project");
    var entry = await workspace.OpenProjectAsync(entryPath);
    var solution = entry.Solution;
    // Workspaces exposes the documents but not the resolved MSBuild import graph.
    using var evaluation = new Microsoft.Build.Evaluation.ProjectCollection(new Dictionary<string, string>(properties)
    {
        ["DesignTimeBuild"] = "true",
        ["BuildingInsideVisualStudio"] = "true",
        ["BuildProjectReferences"] = "false",
        ["ProvideCommandLineArgs"] = "true",
        ["SkipCompilerExecution"] = "true"
    });
    var projects = new List<object>();
    var files = new SortedSet<string>(StringComparer.Ordinal);
    var documents = new SortedSet<string>(StringComparer.Ordinal);
    var describe = args is ["--describe"];
    var calls = args is ["--calls"];
    var file = describe || calls ? null : input.GetProperty("file").GetString();
    var position = describe || calls ? -1 : input.GetProperty("position").GetInt32();
    foreach (var item in solution.Projects.OrderBy(p => p.FilePath, StringComparer.Ordinal))
    {
        var compiled = await item.GetCompilationAsync() as CSharpCompilation
            ?? throw new InvalidDataException("Expected a C# project");
        var name = Relative(item.FilePath!);
        var links = item.ProjectReferences.Select(r => Relative(solution.GetProject(r.ProjectId)!.FilePath!))
            .Order(StringComparer.Ordinal).ToArray();
        files.Add(name);
        try
        {
            var evaluated = evaluation.LoadProject(item.FilePath!);
            if (managed)
            {
                var assets = evaluated.GetPropertyValue("ProjectAssetsFile");
                if (evaluated.GetPropertyValue("UsingMicrosoftNETSdk") != "true" ||
                    evaluated.GetPropertyValue("TargetFramework") != framework ||
                    evaluated.GetPropertyValue("TargetFrameworks") != "" ||
                    !Path.IsPathFullyQualified(assets))
                    return new { gap = "unsupported SDK project" };
                files.Add(Relative(assets));
                using var restored = JsonDocument.Parse(File.ReadAllBytes(assets));
                var restore = restored.RootElement.GetProperty("project").GetProperty("restore");
                var frameworks = restore.GetProperty("originalTargetFrameworks");
                if (restore.GetProperty("projectPath").GetString() != item.FilePath ||
                    frameworks.GetArrayLength() != 1 || frameworks[0].GetString() != framework)
                    return new { gap = "incompatible restore assets" };
                var restoredLinks = restore.GetProperty("frameworks").GetProperty(framework)
                    .GetProperty("projectReferences").EnumerateObject()
                    .Select(r => Relative(r.Name)).Order(StringComparer.Ordinal);
                if (!links.SequenceEqual(restoredLinks))
                    return new { gap = "project references changed since restore" };
            }
            if (managed && evaluated.Imports.Select(i => i.ImportedProject).Append(evaluated.Xml)
                .Where(xml => LocalPath(xml.FullPath) is not null)
                .Any(xml => xml.AllChildren.Any(element =>
                    Unverified(element.Condition, Path.GetDirectoryName(item.FilePath!)!, xml.DirectoryPath))))
                return new { gap = "unsupported-inputs" };
            foreach (var import in evaluated.Imports)
                if (LocalPath(import.ImportedProject.FullPath) is { } local)
                    files.Add(local);
                else if (managed && LocalPath(import.ImportingElement.ContainingProject.FullPath) is not null &&
                         import.ImportingElement.ContainingProject.Imports.Contains(import.ImportingElement))
                    return new { gap = "unsupported-inputs" };
        }
        catch (Microsoft.Build.Exceptions.InvalidProjectFileException)
        {
            return new { gap = "project evaluation failed" };
        }
        foreach (var document in item.Documents)
        {
            var path = Relative(document.FilePath!);
            files.Add(path);
            documents.Add(path);
            if (!describe && (await document.GetTextAsync()).ToString() != File.ReadAllText(document.FilePath!))
                throw new InvalidDataException("Source changed during project loading");
        }
        foreach (var diagnostic in compiled.GetDiagnostics())
        {
            if (diagnostic.Severity != DiagnosticSeverity.Error) continue;
            var location = diagnostic.Location;
            if (diagnostic.Id == "CS0121" && location.SourceTree is { } source &&
                Relative(source.FilePath) == file && location.SourceSpan.Contains(position))
                continue;
            return new { gap = diagnostic.Id };
        }
        var parsed = (CSharpParseOptions)item.ParseOptions!;
        var references = compiled.ReferencedAssemblyNames.Select(a => a.ToString()).Order(StringComparer.Ordinal);
        projects.Add(new {
            name, assembly = compiled.Assembly.Identity.ToString(),
            language = parsed.LanguageVersion.ToString(),
            defines = parsed.PreprocessorSymbolNames.Order(StringComparer.Ordinal),
            nullable = compiled.Options.NullableContextOptions.ToString(),
            optimization = compiled.Options.OptimizationLevel.ToString(),
            links,
            references = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(string.Join("\n", references))))
        });
    }
    if (workspace.Diagnostics.Any())
        return new { gap = "workspace diagnostics" };

    object build = managed
        ? new { project, configuration, framework, projects, files, documents, protocol }
        : new { project, configuration, framework, projects, files, documents };
    if (describe)
        return build;

    var hashes = input.GetProperty("hashes");
    foreach (var path in files)
    {
        var actual = Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(Path.Combine(root, path))));
        if (!hashes.TryGetProperty(path, out var expected) || actual != expected.GetString())
            return new { gap = "project input changed" };
    }

    var facts = new List<object>();

    object Range(Location loc) =>
        new { file = Relative(loc.SourceTree!.FilePath!), start = loc.SourceSpan.Start, end = loc.SourceSpan.End };

    if (calls)
    {
        foreach (var document in solution.Projects.SelectMany(p => p.Documents)
                     .OrderBy(d => d.FilePath, StringComparer.Ordinal))
        {
            await foreach (var fact in CallFact.Query(document))
            {
                var site = Range(fact.Site);
                if (fact.Target is null)
                    facts.Add(new { site, role = "unavailable" });
                else
                    facts.Add(new { site, role = fact.Direct ? "call" : "declaration",
                        display = fact.Display, owner = Range(fact.Owner), target = Range(fact.Target),
                        sharedBody = fact.SharedBody is { } body ? Range(body) : null });
            }
        }
        return new { provider, build, calls = facts };
    }

    var caller = entry.Documents.Single(d => Relative(d.FilePath!) == file);
    var compilation = await entry.GetCompilationAsync();
    var tree = await caller.GetSyntaxTreeAsync();

    async Task Add(string role, Location site, ISymbol symbol)
    {
        var source = await SymbolFinder.FindSourceDefinitionAsync(symbol, solution) ?? symbol;
        facts.Add(new { role, site = Range(site), display = symbol.ToDisplayString(),
                        targets = source.Locations.Where(l => l.IsInSource).Select(Range) });
    }

    foreach (var fact in PointFact.Query(compilation!, tree!, position))
    {
        await Add(fact.Role, fact.Site, fact.Symbol);
        if (fact.Role == "declaration" && fact.Symbol.ContainingType.TypeKind == TypeKind.Interface)
        {
            var implementations = await SymbolFinder.FindImplementationsAsync(fact.Symbol, solution);
            foreach (var impl in implementations.OrderBy(m => m.ToDisplayString(), StringComparer.Ordinal))
                await Add("candidate", fact.Site, impl);
        }
    }
    return new { provider, file, position, facts, build };
}
