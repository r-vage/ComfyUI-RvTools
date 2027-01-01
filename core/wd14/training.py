"""Fine-tune a WD14 sigmoid classifier from frozen ONNX features."""

import json
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image, ImageOps

from .dataset import model_files, scan, vocabulary
from .images import prepare_image

DEFAULTS = dict(epochs=10, batch=16, learning_rate=0.0001, validation=0.2, seed=42, device="auto")


def settings(options):
    if not isinstance(options, dict) or options.keys() - DEFAULTS.keys():
        raise ValueError("Invalid training settings.")
    values = DEFAULTS | options
    for name, low, high in (("epochs", 1, 200), ("batch", 1, 512), ("seed", 0, 2147483647),
                            ("learning_rate", 0.000001, 0.1), ("validation", 0.05, 0.5)):
        value = values[name]
        types = (int,) if isinstance(DEFAULTS[name], int) else (int, float)
        if type(value) not in types or not low <= value <= high:
            raise ValueError(f"{name} must be between {low} and {high}.")
    if values["device"] not in ("cpu", "auto", "cuda"):
        raise ValueError("Choose Auto, CPU or CUDA.")
    return values


def _classifier(graph, count):
    """Recognize Gemm or MatMul + Add by following the output backwards."""
    from onnx import TensorProto, helper, numpy_helper

    if len(graph.input) != 1 or len(graph.output) != 1:
        raise ValueError("Expected a single WD14 input and output.")
    image = graph.input[0].type.tensor_type
    dims = [d.dim_value for d in image.shape.dim]
    if (image.elem_type != TensorProto.FLOAT or len(dims) != 4 or dims[0] not in (0, 1)
            or not 1 <= dims[1] == dims[2] <= 4096 or dims[3] != 3):
        raise ValueError("Expected float32 WD14 images in square NHWC format.")
    producers = {output: node for node in graph.node for output in node.output}
    params = {tensor.name: tensor for tensor in graph.initializer}
    error = "Expected an inline WD14 linear classifier followed by Sigmoid."
    sigmoid = producers.get(graph.output[0].name)
    if sigmoid is None or sigmoid.op_type != "Sigmoid":
        raise ValueError(error)
    linear = producers.get(sigmoid.input[0])
    if linear is None:
        raise ValueError(error)
    transpose = False
    if linear.op_type == "Gemm" and len(linear.input) == 3:
        hidden, weight, bias = linear.input
        attr = {a.name: helper.get_attribute_value(a) for a in linear.attribute}
        if attr.get("transA", 0) or attr.get("alpha", 1) != 1 or attr.get("beta", 1) != 1:
            raise ValueError(error)
        transpose = bool(attr.get("transB", 0))
    elif linear.op_type == "Add":
        middle, bias = linear.input
        if middle in params:
            middle, bias = bias, middle
        matmul = producers.get(middle)
        if matmul is None or matmul.op_type != "MatMul":
            raise ValueError(error)
        hidden, weight = matmul.input
    else:
        raise ValueError(error)
    if (weight not in params or bias not in params or
            any(sum(name in node.input for node in graph.node) != 1 for name in (weight, bias))):
        raise ValueError(error)
    w, b = [numpy_helper.to_array(params[name]).copy() for name in (weight, bias)]
    if not transpose:
        w = w.T
    if w.dtype != np.float32 or b.dtype != np.float32 or w.ndim != 2 or w.shape[0] != count or b.shape != (count,):
        raise ValueError("WD14 classifier dimensions or types do not match the tag CSV.")

    def write_back():
        params[weight].CopyFrom(numpy_helper.from_array(w if transpose else w.T, weight))
        params[bias].CopyFrom(numpy_helper.from_array(b, bias))

    return dims[1], hidden, w, b, write_back


def _session(path, device):
    import torch
    import onnxruntime as ort

    providers = ["CPUExecutionProvider"]
    if device != "cpu" and torch.cuda.is_available() and "CUDAExecutionProvider" in ort.get_available_providers():
        providers.insert(0, "CUDAExecutionProvider")
    if device == "cuda" and len(providers) == 1:
        raise ValueError("CUDA is unavailable in ONNX Runtime. Choose Auto or CPU.")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    session = ort.InferenceSession(str(path), sess_options=opts, providers=providers)
    if device == "cuda" and providers[0] not in session.get_providers():
        raise ValueError("ONNX Runtime could not start CUDA. Choose Auto or CPU.")
    if device == "cuda":
        session.disable_fallback()
    return session


def _pixels(path, size):
    with Image.open(path) as image:
        return prepare_image(ImageOps.exif_transpose(image), size)


def _features(path, device, images, size, w, b, progress):
    import torch

    session = _session(path, device)
    features = np.empty((len(images), w.shape[1]), dtype=np.float32)
    for i, image in enumerate(images):
        pixels = _pixels(image, size)
        scores, feature = session.run(None, {session.get_inputs()[0].name: pixels})
        if feature.shape != (1, w.shape[1]) or not np.isfinite(feature).all():
            raise ValueError("Unexpected WD14 feature shape or non-finite features.")
        if i == 0:
            reference = torch.from_numpy(feature @ w.T + b).sigmoid().numpy()
            if scores.shape != reference.shape or not np.allclose(reference, scores, atol=0.002):
                raise ValueError("The classifier does not reproduce the original model.")
        features[i] = feature[0]
        progress("Features", i + 1, len(images), provider=session.get_providers()[0])
    return torch.from_numpy(features), session.get_providers()[0]


def _fit(features, labels, w, b, config, progress):
    """Train only columns observed in the training split. Hold out entire images."""
    import torch
    from torch.nn import functional as F

    rng = np.random.default_rng(config["seed"])
    order = rng.permutation(len(labels))
    n = max(1, round(len(order) * config["validation"]))
    valid, train = order[:n], order[n:]
    cols = sorted({col for i in train for col in labels[i]})
    lookup = {col: j for j, col in enumerate(cols)}
    weight = torch.nn.Parameter(torch.from_numpy(w[cols]))
    bias = torch.nn.Parameter(torch.from_numpy(b[cols]))
    optimizer = torch.optim.Adam([weight, bias], lr=config["learning_rate"])

    def batches(indices):
        step = config["batch"]
        for start in range(0, len(indices), step):
            batch = indices[start:start + step]
            target = torch.zeros((len(batch), len(cols)))
            for row, i in enumerate(batch):
                target[row, [lookup[c] for c in labels[i] if c in lookup]] = 1
            yield F.binary_cross_entropy_with_logits(F.linear(features[batch], weight, bias), target), len(batch)

    @torch.no_grad()
    def evaluate():
        return sum(loss.item() * size for loss, size in batches(valid)) / len(valid)

    baseline = evaluate()
    best = float("inf")
    for epoch in range(1, config["epochs"] + 1):
        for loss, _ in batches(rng.permutation(train)):
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
        metric = evaluate()
        if not np.isfinite(metric):
            raise ValueError("Training diverged. Reduce the learning rate.")
        if metric < best:
            best, best_epoch = metric, epoch
            w[cols] = weight.detach().numpy()
            b[cols] = bias.detach().numpy()
        progress("Training", epoch, config["epochs"], loss=metric)
    return int(valid[0]), dict(train=len(train), validation=n, tags=len(cols), baseline=baseline, loss=best,
                               best_epoch=best_epoch)


def train(model: Path, images: Path, output: Path, options, progress=lambda *a, **k: None):
    import torch
    import onnx

    config = settings(options)
    if output.exists() or output.is_symlink():
        raise FileExistsError("Choose a new export folder.")
    progress("Checking dataset", 0, 1)
    count, vocab = vocabulary(model)
    rows = scan(images, vocab)
    usable = [r for r in rows if r["usable"]]
    if len(usable) < 2:
        raise ValueError("At least two readable images with matching tags are required.")
    paths = [images / r["image"] for r in usable]
    weights, csv = model_files(model)
    progress("Reading classifier", 0, 1)
    network = onnx.load(weights, load_external_data=False)
    if any(t.external_data for t in network.graph.initializer):
        raise ValueError("External ONNX weight files are unsupported.")
    size, hidden, w, b, write_back = _classifier(network.graph, count)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".wd14-", dir=output.parent) as tmp:
        stage = Path(tmp) / "export"
        stage.mkdir()
        target = stage / "model.onnx"
        feature = onnx.helper.make_tensor_value_info(hidden, onnx.TensorProto.FLOAT, [None, w.shape[1]])
        network.graph.output.append(feature)
        target.write_bytes(network.SerializeToString())
        del network.graph.output[-1]
        features, provider = _features(target, config["device"], paths, size, w, b, progress)
        probe, report = _fit(features, [r["indices"] for r in usable], w, b, config, progress)
        progress("Verifying export", 0, 1)
        write_back()
        target.write_bytes(network.SerializeToString())
        del write_back, network
        onnx.checker.check_model(str(target))
        (stage / "selected_tags.csv").write_bytes(csv.read_bytes())
        if vocabulary(stage) != (count, vocab):
            raise ValueError("The source vocabulary changed during training.")
        session = _session(target, config["device"])
        pixels = _pixels(paths[probe], size)
        actual = session.run(None, {session.get_inputs()[0].name: pixels})[0]
        expected = torch.from_numpy(features[probe:probe + 1].numpy() @ w.T + b).sigmoid().numpy()
        if actual.shape != (1, count) or not np.allclose(actual, expected, atol=0.002):
            raise ValueError("ONNX verification failed on a held-out image.")
        report.update(provider=provider, settings=config, skipped=len(rows) - len(usable))
        (stage / "training.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        del session
        if output.exists() or output.is_symlink():
            raise FileExistsError("Choose a new export folder.")
        stage.rename(output)
    return report
