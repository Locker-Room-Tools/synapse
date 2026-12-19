using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using Microsoft.CodeAnalysis.FindSymbols;
using Microsoft.CodeAnalysis.Operations;

internal sealed record CallFact(Location Site, Location Owner, Location? Target, string Display, bool Direct,
    Location? SharedBody = null)
{
    internal static async IAsyncEnumerable<CallFact> Query(Document document)
    {
        var model = await document.GetSemanticModelAsync() ?? throw new InvalidDataException("Missing model");
        var root = await model.SyntaxTree.GetRootAsync();
        foreach (var call in root.DescendantNodes())
        {
            var name = call switch
            {
                InvocationExpressionSyntax { Expression: SimpleNameSyntax simple } => simple,
                InvocationExpressionSyntax { Expression: MemberAccessExpressionSyntax member } => member.Name,
                InvocationExpressionSyntax { Expression: MemberBindingExpressionSyntax binding } => binding.Name,
                ObjectCreationExpressionSyntax { Type: IdentifierNameSyntax id } => id,
                ObjectCreationExpressionSyntax { Type: QualifiedNameSyntax { Right: IdentifierNameSyntax id } } => id,
                _ => null
            };
            if (name is null ||
                model.GetEnclosingSymbol(call.SpanStart) is not IMethodSymbol
                    { MethodKind: MethodKind.Ordinary, Locations: [var owner] } ||
                owner.SourceTree != model.SyntaxTree)
                continue;

            var site = name.Identifier.GetLocation();
            var operation = model.GetOperation(call);
            var method = operation switch
            {
                IInvocationOperation { TargetMethod: { MethodKind: MethodKind.Ordinary } targetMethod }
                    => targetMethod,
                IObjectCreationOperation
                    { Constructor: { MethodKind: MethodKind.Constructor, IsImplicitlyDeclared: false } ctor }
                    => ctor,
                _ => null
            };
            if (method is null)
            {
                if (call is ObjectCreationExpressionSyntax) continue;
                yield return new(site, owner, null, "", false);
                continue;
            }

            var source = await SymbolFinder.FindSourceDefinitionAsync(
                method.OriginalDefinition, document.Project.Solution);
            if (source is not IMethodSymbol { Locations: [{ IsInSource: true } target] } ||
                target.SourceTree!.GetText().ToString(target.SourceSpan) != name.Identifier.Text)
            {
                yield return new(site, owner, null, "", false);
                continue;
            }

            // Primary constructors can point at the type name itself.
            if (method.MethodKind == MethodKind.Constructor &&
                (source.DeclaringSyntaxReferences is not [var syntax] ||
                 syntax.GetSyntax() is not ConstructorDeclarationSyntax constructor ||
                 (constructor.Body is null && constructor.ExpressionBody is null)))
                continue;

            // A selected virtual slot does not identify the runtime implementation.
            var direct = operation is not IInvocationOperation { IsVirtual: true } &&
                !method.IsVirtual && !method.IsAbstract &&
                !method.IsOverride && method.ContainingType.TypeKind != TypeKind.Interface &&
                !method.IsPartialDefinition && !method.IsConditional;
            // A conditional signature can end before the block shared by both branches.
            var shared = direct && call.FirstAncestorOrSelf<MethodDeclarationSyntax>() is
                { Body: { } body } declaration && declaration.Identifier.Span == owner.SourceSpan &&
                body.Span.Contains(site.SourceSpan) &&
                body.GetLeadingTrivia().Any(t => t.GetStructure() is EndIfDirectiveTriviaSyntax)
                ? body.GetLocation() : null;
            yield return new(site, owner, target, method.ToDisplayString(), direct, shared);
        }
    }
}
