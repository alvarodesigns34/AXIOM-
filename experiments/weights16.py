# Pesos en fp16, cálculo en fp32: cada inicializador grande se guarda en fp16 y un Cast lo devuelve a fp32.
import sys, onnx, numpy as np
from onnx import numpy_helper, helper, TensorProto
src, dst = sys.argv[1:3]
m = onnx.load(src)
g = m.graph
new_inits, casts, n = [], [], 0
for init in g.initializer:
    if init.data_type == TensorProto.FLOAT and np.prod(init.dims) >= 1024:
        a = numpy_helper.to_array(init).astype(np.float16)
        name16 = init.name + '__fp16'
        new_inits.append(numpy_helper.from_array(a, name16))
        casts.append(helper.make_node('Cast', [name16], [init.name], to=TensorProto.FLOAT, name=init.name + '__cast'))
        n += 1
    else:
        new_inits.append(init)
del g.initializer[:]
g.initializer.extend(new_inits)
nodes = list(g.node)
del g.node[:]
g.node.extend(casts + nodes)
onnx.save(m, dst)
print('inicializadores en fp16:', n)
