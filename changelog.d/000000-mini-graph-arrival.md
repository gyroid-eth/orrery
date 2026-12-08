### Mini graph の Telemetry 表示で Mail の着信を波紋と件名で知らせる

Telemetry 表示は更新のたびに SVG を作り直していたため、飛んでいる comet が消えて着信（`onArrival`）まで届かず、波紋も件名も出ませんでした。描画中の comet と波紋を次の描画へ引き継ぐようにしました。また Telemetry の node は `.orrery-caption` ではなく役割の `text.annot-lab` を持つため、着信した件名をその位置に 2 秒表示し、そのあと元の役割へ戻します。ほかの表示の動きは変えていません。
