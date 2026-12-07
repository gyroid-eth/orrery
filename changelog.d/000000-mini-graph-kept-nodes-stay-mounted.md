### mini graph の丸が描き直しで外れないように修正

Telemetry の mini graph は、残す丸を毎回 SVG から外して付け直していたため、MutationObserver には全ノードの removed→added が見え、作業中の丸の回転も最初からやり直していました。残す丸は document に付けたまま中身だけを更新し、何も変わっていないときは描き直さないようにしました。線・丸・名札の重なり順と、agent・線の追加と削除の反映はこれまでどおりです。
