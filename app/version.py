"""The version of the app: what the updater compares and the installer shows.

Raise VERSION for every release (MAJOR.MINOR.PATCH) and say in CHANGES what is
new. When both are pushed and the checks on Windows pass, the release is
published (.github/workflows/windows.yml) and the installed copies offer it.
"""
VERSION = "1.0.0"

# A line each, for the people who use it: the app shows them with the update.
CHANGES = (
    "설치 파일이 생겼어요. 설치할 폴더를 고를 수 있어요",
    "앱에서 바로 새 버전으로 업데이트할 수 있어요",
    "매일 자동 클리핑이 배터리를 쓰거나 PC가 꺼져 있던 날에도 실행되고, 안 되면 이유를 알려 줘요",
    "다른 웹사이트가 이 앱에 파일을 올리거나 클리핑을 시작하지 못하게 막았어요",
)
