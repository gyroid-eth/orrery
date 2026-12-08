### Changed

- The closed Goo menu no longer redraws every frame. Once it is closed and at rest, its frame loop stops and the gentle breathing is handed to a compositor animation at the same phase, so the cockpit stops using the GPU and CPU while nothing moves. Opening, closing and notifications wake the loop as before.
