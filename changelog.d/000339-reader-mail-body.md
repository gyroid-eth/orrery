### Reader の Mail カードで本文全体を読めるようにする

message id のある preview カードは、開いたときに `/telemetry/mail/message` から本文を一度だけ取得して全体を表示します。取得できない場合や id のない古い通知は、これまでどおり preview のままです。
