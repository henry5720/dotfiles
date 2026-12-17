"""測試預期值用的鏈頭讀取器,不更動 production 模型設定。"""


def model_head(model):
    """取 string、候補 list(可巢狀)或 {id, variant?} 的鏈頭,不修改輸入。

    只讀鏈頭,不檢查未選中的候補或整份 OpenCode schema。
    """
    path = "model"
    seen = set()
    while isinstance(model, list):
        if not model:
            raise ValueError(f"{path}: 候補 list 不能為空")
        if id(model) in seen:
            raise ValueError(f"{path}: 候補 list 不能循環引用")
        seen.add(id(model))
        model = model[0]
        path += "[0]"
    if isinstance(model, dict):
        if "id" not in model:
            raise ValueError(f"{path}: model dict 缺少 id")
        if "variant" in model and not isinstance(model["variant"], str):
            raise ValueError(f"{path}.variant: 必須是字串")
        model = model["id"]
        path += ".id"
    if not isinstance(model, str) or not model.strip():
        raise ValueError(f"{path}: 必須是非空 model id 字串")
    return model
