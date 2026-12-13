using System.Reflection;
using System.Text;
using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

var config = JsonSerializer.Deserialize<Options>(Console.ReadLine()!)!;
var defines = Enumerable.Range(5, 7).Select(n => $"NET{n}_0_OR_GREATER")
    .Concat(["NET", "NET11_0", "NETCOREAPP"]).Concat(config.Defines);
var options = CSharpParseOptions.Default.WithPreprocessorSymbols(defines);
var files = new Dictionary<SyntaxTree, Source>();
foreach (var path in Directory.EnumerateFiles(config.Source, "*.cs", SearchOption.AllDirectories)
             .Order(StringComparer.Ordinal))
{
    var bytes = File.ReadAllBytes(path);
    var bom = bytes.AsSpan().StartsWith(Encoding.UTF8.Preamble) ? 3 : 0;
    var source = new UTF8Encoding(false, true).GetString(bytes.AsSpan(bom));
    var file = Path.GetRelativePath(".", path).Replace(Path.DirectorySeparatorChar, '/');
    files.Add(CSharpSyntaxTree.ParseText(source, options, file), new Source(source, bom));
}

var assemblies = ((string)AppContext.GetData("TRUSTED_PLATFORM_ASSEMBLIES")!)
    .Split(Path.PathSeparator).Concat(config.References)
    .Select(path => MetadataReference.CreateFromFile(path));
Compilation compilation = CSharpCompilation.Create("Inventory", files.Keys, assemblies,
    new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary, allowUnsafe: true));
if (config.RegexGenerator is string generator)
{
    var type = Assembly.LoadFrom(generator)
        .GetType("System.Text.RegularExpressions.Generator.RegexGenerator", true)!;
    var regex = (IIncrementalGenerator)Activator.CreateInstance(type)!;
    CSharpGeneratorDriver.Create([regex.AsSourceGenerator()], parseOptions: options)
        .RunGeneratorsAndUpdateCompilation(compilation, out compilation, out var diagnostics);
    foreach (var diagnostic in diagnostics) Console.Error.WriteLine(diagnostic);
}
var errors = compilation.GetDiagnostics().Where(d => d.Severity == DiagnosticSeverity.Error).ToList();
if (errors.Count != 0)
{
    Console.Error.WriteLine($"Compilation errors {errors.Count}");
    foreach (var error in errors.Take(10)) Console.Error.WriteLine(error);
    return 1;
}

Endpoint? Declaration(SyntaxNode? node)
{
    if (node == null || !files.TryGetValue(node.SyntaxTree, out var source)) return null;
    (string kind, SyntaxToken token) = node switch
    {
        MethodDeclarationSyntax m => ("method", m.Identifier),
        LocalFunctionStatementSyntax l => ("function", l.Identifier),
        ConstructorDeclarationSyntax c => ("constructor", c.Identifier),
        PropertyDeclarationSyntax p => ("property", p.Identifier),
        ClassDeclarationSyntax c => ("class", c.Identifier),
        StructDeclarationSyntax s => ("struct", s.Identifier),
        RecordDeclarationSyntax r => ("record", r.Identifier),
        _ => ("", default)
    };
    if (kind == "") return null;
    return new Endpoint(node.SyntaxTree.FilePath, source.Offset(node.SpanStart), kind, token.Text);
}

foreach (var (tree, source) in files)
{
    var model = compilation.GetSemanticModel(tree);
    var sites = new List<object>();
    var unkeyed = new Dictionary<string, int> { ["invocation"] = 0, ["object-creation"] = 0 };
    foreach (var call in tree.GetRoot().DescendantNodes()
                 .Where(n => n is InvocationExpressionSyntax or BaseObjectCreationExpressionSyntax))
    {
        var creationSite = call is BaseObjectCreationExpressionSyntax;
        var use = creationSite ? "object-creation" : "invocation";
        var expression = call switch
        {
            InvocationExpressionSyntax invocation => invocation.Expression,
            ObjectCreationExpressionSyntax creation => creation.Type,
            _ => null
        };
        var name = expression switch
        {
            MemberAccessExpressionSyntax access => access.Name,
            MemberBindingExpressionSyntax binding => binding.Name,
            QualifiedNameSyntax qualified => qualified.Right,
            AliasQualifiedNameSyntax alias => alias.Name,
            SimpleNameSyntax simple => simple,
            _ => null
        };
        if (name == null)
        {
            unkeyed[use]++;
            continue;
        }
        var owner = call.Ancestors().FirstOrDefault(n => n is MemberDeclarationSyntax
            or AnonymousFunctionExpressionSyntax or LocalFunctionStatementSyntax);
        var caller = owner is TypeDeclarationSyntax ? null : Declaration(owner);
        var symbol = model.GetSymbolInfo(call).Symbol as IMethodSymbol;
        var target = (symbol?.ReducedFrom ?? symbol)?.OriginalDefinition;
        var declaration = target?.DeclaringSyntaxReferences.SingleOrDefault()?.GetSyntax();
        // A type reference can locate the constructed type without selecting a constructor.
        var types = creationSite && target != null
            ? target.ContainingType.OriginalDefinition.DeclaringSyntaxReferences
                .Select(r => Declaration(r.GetSyntax())).OfType<Endpoint>().ToArray()
            : [];
        var endpoint = Declaration(declaration);
        if (creationSite && endpoint?.kind != "constructor") endpoint = null;
        var kind = target switch
        {
            null => model.GetOperation(call) is Microsoft.CodeAnalysis.Operations.INameOfOperation
                ? "nameof" : "unbound",
            { MethodKind: MethodKind.DelegateInvoke } => "delegate",
            _ when endpoint is null && types.Length > 0 => "implicit",
            _ when endpoint is null => "external",
            _ when target.ContainingType.TypeKind == TypeKind.Interface => "interface",
            _ when symbol?.ReducedFrom != null => "extension",
            _ => endpoint.kind
        };
        var line = tree.GetText().Lines.GetLineFromPosition(name.SpanStart);
        sites.Add(new
        {
            line = line.LineNumber + 1,
            col = source.Offset(name.SpanStart) - (line.Start == 0 ? 0 : source.Offset(line.Start)) + 1,
            use,
            caller, target = endpoint, types, kind, binding = target?.ToDisplayString()
        });
    }
    Console.WriteLine(JsonSerializer.Serialize(new { file = tree.FilePath, sites, unkeyed }));
}
return 0;

record Options(string Source, string[] References, string[] Defines, string? RegexGenerator);
record Endpoint(string file, int offset, string kind, string name);
record Source(string Text, int Bom)
{
    public int Offset(int index) => Bom + Encoding.UTF8.GetByteCount(Text.AsSpan(0, index));
}
