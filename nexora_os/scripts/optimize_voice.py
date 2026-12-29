"""Build and validate the local Kokoro CPU graph. Build dependency: onnx==1.17.0."""
import hashlib
from pathlib import Path
import statistics
import tempfile
import time

import numpy as np
import onnx
from onnx import helper, numpy_helper
import onnxruntime as ort
from kokoro_onnx import Kokoro

MODELS = Path(__file__).resolve().parents[1] / "models/speech"
SOURCE = MODELS / "kokoro-v1.0.int8.onnx"
DEST = MODELS / "kokoro-v1.0.cpu.onnx"
SOURCE_ID = "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb"


def convert(target):
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SOURCE_ID:
        raise ValueError("This optimizer expects the bundled Kokoro v1.0 int8 export.")
    model = onnx.load(SOURCE)
    graph = model.graph
    weights = {w.name:w for w in graph.initializer}
    rewritten = []
    count = 0
    for node in graph.node:
        if node.op_type != "ConvInteger" or "/generator/" not in node.name:
            rewritten.append(node)
            continue
        # Preserve the quantizer and bias path. Center both operands before
        # switching the slow 1-D integer convolution to the CPU float kernel.
        x, weight, zero, weight_zero = node.input
        w = numpy_helper.to_array(weights[weight]).astype(np.float32)
        w -= numpy_helper.to_array(weights[weight_zero])
        # A uint8 activation minus its zero point has magnitude <= 255.
        # Every product and partial sum must be exactly representable in FP32.
        bound = np.abs(w).reshape(len(w), -1).sum(axis=1,dtype=np.float64).max()*255
        if bound >= 2**24:
            raise ValueError("Accumulator range exceeds exact float32 integers")
        prefix = node.name + "_cpu_"
        graph.initializer.append(numpy_helper.from_array(w, prefix+"weight"))
        attrs = {a.name:helper.get_attribute_value(a) for a in node.attribute}
        rewritten.extend([
            helper.make_node("Cast",[x],[prefix+"x"],to=onnx.TensorProto.FLOAT),
            helper.make_node("Cast",[zero],[prefix+"zero"],to=onnx.TensorProto.FLOAT),
            helper.make_node("Sub",[prefix+"x",prefix+"zero"],[prefix+"input"]),
            helper.make_node("Conv",[prefix+"input",prefix+"weight"],[prefix+"sum"],name=prefix+"conv",**attrs),
            helper.make_node("Cast",[prefix+"sum"],list(node.output),to=onnx.TensorProto.INT32),
        ])
        count += 1
    if count != 50:
        raise ValueError("Unexpected generator layout")
    del graph.node[:]
    graph.node.extend(rewritten)
    used = {key for node in rewritten for key in node.input}
    keep = [w for w in graph.initializer if w.name in used]
    del graph.initializer[:]
    graph.initializer.extend(keep)
    onnx.checker.check_model(model)
    onnx.save(model, target)


def load(path):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 6
    session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    return Kokoro.from_session(session, str(MODELS/"voices-v1.0.bin"))


def verify(candidate):
    original, optimized = load(SOURCE), load(candidate)
    elapsed = [[],[]]
    for line, first, second, mix, speed in [
        ("Hello, I'm Kai.", "am_michael", "am_onyx", .22, .99),
        ("What can I do for you?", "af_heart", "af_sarah", .22, .99),
        ("Yes! Your new report is ready.", "af_heart", "af_bella", .49, 1.055),
        ("Let me check the connection for you.", "am_michael", "am_onyx", .32, .915),
    ]:
        voice = (1-mix)*original.get_voice_style(first)+mix*original.get_voice_style(second)
        outputs = []
        for index,model in enumerate((original,optimized)):
            start = time.perf_counter()
            samples,rate = model.create(line, voice=voice, speed=speed, lang="en-us")
            elapsed[index].append(time.perf_counter()-start)
            if rate != 24000 or not np.isfinite(samples).all() or np.std(samples)<.001:
                raise ValueError("Invalid audio")
            outputs.append(samples)
        if not np.array_equal(*outputs):
            raise ValueError(f"Audio differs for {first}, lengths {list(map(len,outputs))}")
        print(first, len(samples), "identical samples", *(round(t[-1],3) for t in elapsed), flush=True)
    old,new = map(statistics.median,elapsed)
    print(f"Median synthesis {old:.3f}s -> {new:.3f}s")
    if new >= old:
        raise ValueError("Original model was faster on this hardware")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=MODELS) as folder:
        candidate = Path(folder)/DEST.name
        convert(candidate)
        verify(candidate)
        candidate.replace(DEST)
