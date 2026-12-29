## 0.10.0 (2026-12-29)


### Features
* communicate over loopback HTTP and drop pywin32 (#291) ([`da424da`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/da424da9274a6ec6e4af853f45a0b927fb62eab5))
* communicate over loopback HTTP and drop pywin32 ([`da424da`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/da424da9274a6ec6e4af853f45a0b927fb62eab5))

### Bug Fixes
* handle loopback requests concurrently and keep error bodies ([`da424da`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/da424da9274a6ec6e4af853f45a0b927fb62eab5))
* reject stale addresses, order state changes, log access at debug ([`da424da`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/da424da9274a6ec6e4af853f45a0b927fb62eab5))
* answer /shutdown before exiting and stop polling when rejected ([`da424da`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/da424da9274a6ec6e4af853f45a0b927fb62eab5))
* shut down when the /shutdown response fails, and read PUT bodies first ([`da424da`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/da424da9274a6ec6e4af853f45a0b927fb62eab5))
* queue as many pending connections as the OS allows ([`da424da`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/da424da9274a6ec6e4af853f45a0b927fb62eab5))
* respond 501 to PUT requests for unknown paths ([`da424da`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/da424da9274a6ec6e4af853f45a0b927fb62eab5))
* take the named pipe user SID from the process token (#286) ([`b45bb2d`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/b45bb2d582739b5307cea81d9536c9a59bb44aa2))
* take the named pipe user SID from the process token ([`b45bb2d`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/b45bb2d582739b5307cea81d9536c9a59bb44aa2))
* log named pipe disconnects and timeouts in FrontendRunner requests (#285) ([`9c8d54e`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/9c8d54eb1f19c3de5772ee63d4ed0212237bfc71))


## 0.9.6 (2026-07-21)


### Bug Fixes
* decode subprocess output with errors="backslashreplace" to keep the reader thread alive (#275, #277) ([`8ffb2ed`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/8ffb2ed8929fdfe44058a0b7acea628cdb9bd422), [`67efbac`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/67efbaca674df3ff616ce3fb601a1ec39fa41ebf))


## 0.9.5 (2026-06-18)


### Features
* print adaptor and runtime version on start (#259) ([`cd2178c`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/cd2178ca5a88320cf0245d2dce018e39e42db59a))

### Bug Fixes
* daemon mode wasn't reporting progress (#264) ([`ceff17f`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/ceff17f82fcfc19768c7ec13e7ab8d482094c653))
* retry LookupAccountName with exponential backoff to prevent ERROR_NONE_MAPPED on fresh EC2 instances (#262) ([`0c85c36`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/0c85c3685fa1e52450cc8a8b9b1c107bad403794))
* avoid LookupAccountName for SYSTEM user in named pipe security attributes ([`0c85c36`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/0c85c3685fa1e52450cc8a8b9b1c107bad403794))
* use real PySID in tests to prevent TypeError on Windows ([`0c85c36`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/0c85c3685fa1e52450cc8a8b9b1c107bad403794))


## 0.9.4 (2026-05-26)



### Bug Fixes
* use plain open() when creating empty config files (#260) ([`2d42366`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/2d42366f4312a88928bf9d59ef699ffd810b8708))


## 0.9.3 (2025-11-17)



### Bug Fixes
* path mapping lru cache grows indefinitely (#239) ([`8937f21`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/8937f210a7f268146d12ff20924f7842ffa070c7))


## 0.9.2 (2025-10-02)


### Features
* Add user friendly message when the exectuable isn't found (#219) ([`e908f47`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/e908f47de2fcd7a250065da9815c9ec00350bdd8))


## 0.9.1 (2025-07-09)



### Bug Fixes
* sdist failed to install (#199) ([`71f192b`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/71f192b5f2d70ef89480d7da4c4a52857795c2a1))

## 0.9.0 (2025-01-02)



### Bug Fixes
* Ensure all open uses UTF-8 instead of default encoding. (#171) ([`74fe730`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/74fe7304d8f1033414cda1b0d4a14fec3ee80fa0))

## 0.8.2 (2024-11-29)

This release allows pywin32 version 307 and above to be used as a dependency for this package. Previously, only pywin32 version 308 was allowed.


## 0.8.1 (2024-11-13)


### Features
* Adding optional override for adaptor request timeout default to EntryPoint start method (#149) ([`652164f`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/652164f672a8548ee1f89e430b90378d06bbea34))


## 0.8.0 (2024-06-03)

### BREAKING CHANGES
* handle socket name collisions (#125) ([`a123717`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/a1237171d2fe86e99b4eed5fd7f6f9578ff24aa9))



## 0.7.2 (2024-04-24)

### CI
* add PyPI publish job to publish workflow (#118) ([`1c7cfb7`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/1c7cfb77555e958cd6343bff445aacf657d32bbb))


## 0.7.1 (2024-04-23)



### Bug Fixes
* set correct permission for the test directory. (#107) ([`169f346`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/169f346df8efc5bbcc33eda9859c4bb20fe471f4))

## 0.7.0 (2024-04-01)

### BREAKING CHANGES
* public release (#101) ([`c9be773`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/c9be773e212f6d0b505a2eb52d9a4fde63a476c1))



## 0.6.1 (2024-03-25)



### Bug Fixes
* Add `delete` permission to the`secure_open` (#92) ([`6d066ad`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/6d066ad98f33e1b54a6934c1d244f5938a65ec90))

## 0.6.0 (2024-03-22)


### BREAKING CHANGES
* Move the `named_pipe_helper.py` under the folder `adaptor_runtime_client` (#87) ([`1398c56`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/1398c562fead13564705329838a377468e11c2c1))


### Bug Fixes
* Update request method in windows Client interface to blocking call. (#90) ([`e66d592`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/e66d5927f6f0ede574ae39bcd2616042265baa7c))
* increase max named pipe instances to 4 (#91) ([`7440c53`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/7440c531f3eadabd9496217ad37f7247e17f5358))
* specify max named pipe instances (#86) ([`d959381`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/d95938179b4f605d9315cecec8b80b52f23fb11d))


## 0.5.1 (2024-03-05)


### Features
* add macOS socket support and enable macOS CI (#65) ([`4da070d`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/4da070daef1c23be8c3be6e2fb5921b17a23c79a))


## 0.5.0 (2024-02-21)

### BREAKING CHANGES
* add adaptor interface/data versioning (#73) ([`9575aea`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/9575aeac589b70324d5e02c98c6c45dfb2a42fb6))
* show-config is now a command, remove &#34;run&#34; as default, refactor (#74) ([`8030890`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/8030890903b63b9007e00cd3b0ed2487afe990f3))


### Bug Fixes
* fix signal handling (#76) ([`bc38027`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/bc38027a4f572ea802663054fbc07b7164de3037))

## 0.4.2 (2024-02-13)


### Features
* Add the ability for the adaptor to specify its reentry executable (#69) ([`9647ec8`](https://github.com/OpenJobDescription/openjd-adaptor-runtime-for-python/commit/9647ec88b57af6830ca2892e996967bfeaf2eb9c))


