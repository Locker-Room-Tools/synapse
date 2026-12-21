// Direct Roslyn point queries on the two-file cycle 9 control.
using System.Text;
using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

static object Range(Location loc)
{
    var span = loc.SourceSpan;
    var tree = loc.SourceTree!;
    var text = tree.GetText().ToString();
    int Bytes(int i) => Encoding.UTF8.GetByteCount(text.AsSpan(0, i));
    return new { file = tree.FilePath, start = Bytes(span.Start), end = Bytes(span.End),
                 utf16 = new[] { span.Start, span.End },
                 name = text.Substring(span.Start, span.Length) };
}

var compilation = CSharpCompilation.Create("Example", references:
    [MetadataReference.CreateFromFile(typeof(object).Assembly.Location)],
    options: new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
while (Console.ReadLine() is string line)
{
    using var input = JsonDocument.Parse(line);
    var root = input.RootElement;
    foreach (var file in root.GetProperty("sources").EnumerateObject())
    {
        var old = compilation.SyntaxTrees.SingleOrDefault(t => t.FilePath == file.Name);
        var text = file.Value.GetString()!;
        if (old?.GetText().ToString() == text) continue;
        var tree = CSharpSyntaxTree.ParseText(text, path: file.Name);
        compilation = old is null ? compilation.AddSyntaxTrees(tree)
                                   : compilation.ReplaceSyntaxTree(old, tree);
    }
    var caller = compilation.SyntaxTrees.Single(t => t.FilePath == "caller.cs");
    var model = compilation.GetSemanticModel(caller);
    var positions = root.GetProperty("positions").EnumerateArray().Select(p => p.GetInt32()).ToHashSet();
    var facts = new List<object>();
    foreach (var call in caller.GetRoot().DescendantNodes().OfType<InvocationExpressionSyntax>())
    {
        if (call.Expression is not MemberAccessExpressionSyntax member) continue;
        var token = member.Name.Identifier;
        if (!positions.Remove(Encoding.UTF8.GetByteCount(caller.ToString().AsSpan(0, token.SpanStart)))) continue;
        var info = model.GetSymbolInfo(call);
        void Add(string role, Location site, ISymbol symbol) =>
            facts.Add(new { role, site = Range(site), display = symbol.ToDisplayString(),
                            targets = symbol.Locations.Where(l => l.IsInSource).Select(Range) });
        if (model.GetTypeInfo(member.Expression).Type is { } type)
            Add("type", member.Expression.GetLocation(), type);
        if (info.Symbol is IMethodSymbol selected)
        {
            Add("declaration", token.GetLocation(), selected);
            if (selected.ContainingType.TypeKind == TypeKind.Interface &&
                compilation.GetTypeByMetadataName("Service")?.FindImplementationForInterfaceMember(selected) is { } impl)
                Add("candidate", token.GetLocation(), impl);
        }
        else
            foreach (var alt in info.CandidateSymbols) Add("alternative", token.GetLocation(), alt);
    }
    Console.WriteLine(JsonSerializer.Serialize(new { facts, missing = positions,
        provider = typeof(CSharpCompilation).Assembly.FullName }));
}
