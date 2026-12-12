using System.Text;
using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

var root = Path.GetFullPath(args.Single());
var options = CSharpParseOptions.Default.WithPreprocessorSymbols("SCRIBAN_PUBLIC", "NET", "NET8_0_OR_GREATER");
var trees = Directory.EnumerateFiles(root, "*.cs", SearchOption.AllDirectories)
    .Order(StringComparer.Ordinal)
    .Select(path => CSharpSyntaxTree.ParseText(File.ReadAllText(path), options, Path.GetRelativePath(root, path)))
    .ToArray();
var assemblies = ((string)AppContext.GetData("TRUSTED_PLATFORM_ASSEMBLIES")!)
    .Split(Path.PathSeparator).Select(path => MetadataReference.CreateFromFile(path));
var compilation = CSharpCompilation.Create("Inventory", trees, assemblies,
    new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary, allowUnsafe: true));
var errors = compilation.GetDiagnostics().Where(d => d.Severity == DiagnosticSeverity.Error).ToList();
Console.Error.WriteLine($"Compilation errors {errors.Count}");
foreach (var error in errors.Take(5)) Console.Error.WriteLine(error);
if (errors.Count != 0) return 1;

foreach (var tree in trees)
{
    var model = compilation.GetSemanticModel(tree);
    var text = tree.GetText();
    var source = text.ToString();
    foreach (var call in tree.GetRoot().DescendantNodes().OfType<InvocationExpressionSyntax>())
    {
        var name = call.Expression switch
        {
            MemberAccessExpressionSyntax access => access.Name,
            MemberBindingExpressionSyntax binding => binding.Name,
            SimpleNameSyntax simple => simple,
            _ => null
        };
        if (name is null || model.GetSymbolInfo(call).Symbol is not IMethodSymbol symbol) continue;
        var target = (symbol.ReducedFrom ?? symbol).OriginalDefinition;
        var line = text.Lines.GetLineFromPosition(name.SpanStart);
        var col = Encoding.UTF8.GetByteCount(source.AsSpan(line.Start, name.SpanStart - line.Start)) + 1;
        var location = target.Locations.FirstOrDefault(l => l.IsInSource);
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            file = tree.FilePath.Replace(Path.DirectorySeparatorChar, '/'),
            line = line.LineNumber + 1,
            col,
            methodKind = symbol.MethodKind.ToString(),
            form = call.Expression.Kind().ToString(),
            generic = name is GenericNameSyntax,
            callee = target.ToDisplayString(),
            target = location?.SourceTree?.FilePath?.Replace(Path.DirectorySeparatorChar, '/'),
            declaration = location?.GetLineSpan().StartLinePosition.Line + 1
        }));
    }
}
return 0;
