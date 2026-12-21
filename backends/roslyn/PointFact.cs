using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp.Syntax;

internal sealed record PointFact(string Role, Location Site, ISymbol Symbol)
{
    internal static IEnumerable<PointFact> Query(Compilation compilation, SyntaxTree caller, int position)
    {
        var token = caller.GetRoot().FindToken(position);
        if (token.SpanStart == position && token.Parent is SimpleNameSyntax name &&
            name.Identifier == token)
        {
            var member = name.Parent as MemberAccessExpressionSyntax;
            ExpressionSyntax expression = member is null ? name : member;
            if (expression.Parent is InvocationExpressionSyntax call && call.Expression == expression &&
                (member is null || member.Name == name))
            {
                var model = compilation.GetSemanticModel(caller);
                var info = model.GetSymbolInfo(call);
                if (member is not null && model.GetTypeInfo(member.Expression).Type is { } type)
                    yield return new("type", member.Expression.GetLocation(), type);
                if (info.Symbol is IMethodSymbol selected)
                {
                    yield return new("declaration", token.GetLocation(), selected);
                }
                else
                    foreach (var alt in info.CandidateSymbols)
                        yield return new("alternative", token.GetLocation(), alt);
            }
        }
    }
}
