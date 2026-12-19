using System.Text.Json;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;

var provider = typeof(CSharpCompilation).Assembly.FullName;
if (args is ["--version"])
{
    Console.WriteLine(provider);
    return;
}

using var request = JsonDocument.Parse(Console.OpenStandardInput());
var input = request.RootElement;
var file = input.GetProperty("file").GetString();
var position = input.GetProperty("position").GetInt32();
var trees = input.GetProperty("sources").EnumerateObject()
    .Select(f => CSharpSyntaxTree.ParseText(f.Value.GetString()!, path: f.Name)).ToArray();
var compilation = CSharpCompilation.Create("Synapse", trees,
    [MetadataReference.CreateFromFile(typeof(object).Assembly.Location)],
    new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
var caller = trees.Single(t => t.FilePath == file);
var facts = new List<object>();

static object Range(Location loc) =>
    new { file = loc.SourceTree!.FilePath, start = loc.SourceSpan.Start, end = loc.SourceSpan.End };

void Add(string role, Location site, ISymbol symbol) =>
    facts.Add(new { role, site = Range(site), display = symbol.ToDisplayString(),
                    targets = symbol.Locations.Where(l => l.IsInSource).Select(Range) });

foreach (var fact in PointFact.Query(compilation, caller, position))
{
    Add(fact.Role, fact.Site, fact.Symbol);
    if (fact.Role == "declaration" && fact.Symbol.ContainingType.TypeKind == TypeKind.Interface)
    {
        var implementations = compilation.GetSymbolsWithName(_ => true, SymbolFilter.Type)
            .OfType<INamedTypeSymbol>()
            .Select(t => t.FindImplementationForInterfaceMember(fact.Symbol))
            .OfType<IMethodSymbol>()
            .Where(m => m.ContainingType.TypeKind != TypeKind.Interface)
            .Distinct(SymbolEqualityComparer.Default)
            .OrderBy(m => m!.ToDisplayString(), StringComparer.Ordinal);
        foreach (var impl in implementations)
            Add("candidate", fact.Site, impl!);
    }
}
Console.WriteLine(JsonSerializer.Serialize(new { provider, file, position, facts }));
