import java.security.MessageDigest
import org.jetbrains.kotlin.fir.java.VirtualFileBasedSourceElement
import org.jetbrains.kotlin.ir.declarations.IrClass
import org.jetbrains.kotlin.ir.IrElement
import org.jetbrains.kotlin.ir.symbols.UnsafeDuringIrConstructionAPI
import org.jetbrains.kotlin.ir.visitors.IrVisitorVoid
import org.jetbrains.kotlin.ir.visitors.acceptChildrenVoid
import org.jetbrains.kotlin.backend.common.extensions.IrGenerationExtension
import org.jetbrains.kotlin.backend.common.extensions.IrPluginContext
import org.jetbrains.kotlin.compiler.plugin.CompilerPluginRegistrar
import org.jetbrains.kotlin.compiler.plugin.ExperimentalCompilerApi
import org.jetbrains.kotlin.config.CompilerConfiguration
import org.jetbrains.kotlin.ir.declarations.IrFile
import org.jetbrains.kotlin.ir.declarations.IrFunction
import org.jetbrains.kotlin.ir.declarations.IrModuleFragment
import org.jetbrains.kotlin.ir.declarations.IrSimpleFunction
import org.jetbrains.kotlin.ir.expressions.IrCall
import org.jetbrains.kotlin.ir.types.classFqName
import org.jetbrains.kotlin.ir.util.fqNameWhenAvailable

@OptIn(ExperimentalCompilerApi::class, UnsafeDuringIrConstructionAPI::class)
class SynapseKotlin : CompilerPluginRegistrar(), IrGenerationExtension {
    override val pluginId = "synapse.kotlin"
    override val supportsK2 = true

    override fun ExtensionStorage.registerExtensions(configuration: CompilerConfiguration) {
        IrGenerationExtension.registerExtension(this@SynapseKotlin)
    }

    override fun generate(moduleFragment: IrModuleFragment, pluginContext: IrPluginContext) {
        val multiple = moduleFragment.files.size > 1
        val local = java.lang.Boolean.getBoolean("synapse.kotlin.sources")
        println(if (local) "synapse-kotlin/sources/1" else if (multiple) "synapse-kotlin/2" else "synapse-kotlin/1")
        for (file in moduleFragment.files) {
            if (multiple) println("file\t${file.fileEntry.name}")
            for (owner in file.declarations.filterIsInstance<IrSimpleFunction>()) {
                owner.body?.acceptChildrenVoid(object : IrVisitorVoid() {
                    override fun visitElement(element: IrElement) {
                        element.acceptChildrenVoid(this)
                    }

                    // A nested body cannot inherit the top-level caller.
                    override fun visitFunction(declaration: IrFunction) {}
                    override fun visitClass(declaration: IrClass) {}

                    override fun visitCall(expression: IrCall) {
                        val target = expression.symbol.owner
                        if (local) {
                            val destination = target.parent as? IrFile
                            if (destination != null && target.body != null && expression.origin == null) {
                                println(listOf(owner.name, owner.startOffset, owner.endOffset,
                                    expression.startOffset, expression.endOffset, target.name,
                                    destination.fileEntry.name, target.startOffset).joinToString("\t"))
                            }
                            expression.acceptChildrenVoid(this)
                            return
                        }
                        if (target.dispatchReceiverParameter != null || target.parameters.size != 1) return
                        val source = (target.parent as? IrClass)?.source as? VirtualFileBasedSourceElement
                        val file = source?.virtualFile
                        val digest = file?.let {
                            MessageDigest.getInstance("SHA-256").digest(it.contentsToByteArray()).toHexString()
                        }
                        val parameter = target.parameters.single().type.classFqName
                        println(listOf(owner.name, owner.startOffset, owner.endOffset,
                            expression.startOffset, expression.endOffset, target.fqNameWhenAvailable,
                            parameter, file?.path, digest).joinToString("\t"))
                    }
                })
            }
        }
        println("done")
    }
}
