/* PackIT.exe: a tiny Windows launcher that runs the bundled Python
 * in-process (so the taskbar, Start menu and "Apps" all see PackIT.exe).
 * Layout next to this exe: python312.dll, python312._pth, Lib\, DLLs\, app\main.py */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <stdlib.h>
#include <wchar.h>

typedef int (*PyMainFn)(int, wchar_t **);

static void fail(const wchar_t *what) {
    wchar_t msg[1024];
    _snwprintf(msg, 1024,
               L"PackIT couldn't start: %ls\n\nTry reinstalling PackIT. (Error %lu)", what, GetLastError());
    MessageBoxW(NULL, msg, L"PackIT", MB_ICONERROR | MB_OK);
}

int WINAPI wWinMain(HINSTANCE hi, HINSTANCE hp, PWSTR cmd, int show) {
    (void)hi; (void)hp; (void)cmd; (void)show;
    wchar_t exe[MAX_PATH * 2], dir[MAX_PATH * 2], dll[MAX_PATH * 2], script[MAX_PATH * 2];
    DWORD n = GetModuleFileNameW(NULL, exe, MAX_PATH * 2);
    if (n == 0 || n >= MAX_PATH * 2) { fail(L"the install folder path is too long."); return 1; }
    wcscpy(dir, exe);
    wchar_t *slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;

    _snwprintf(dll, MAX_PATH * 2, L"%ls\\python312.dll", dir);
    _snwprintf(script, MAX_PATH * 2, L"%ls\\app\\main.py", dir);
    SetDllDirectoryW(dir);
    /* never pick up a stray Python from the user's environment */
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1");

    HMODULE py = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!py) { fail(L"python312.dll is missing or damaged."); return 1; }
    PyMainFn py_main = (PyMainFn)GetProcAddress(py, "Py_Main");
    if (!py_main) { fail(L"python312.dll has no Py_Main."); return 1; }

    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    wchar_t **args = (wchar_t **)calloc((size_t)argc + 3, sizeof(wchar_t *));
    int k = 0;
    args[k++] = exe;
    args[k++] = script;
    for (int i = 1; i < argc; i++) args[k++] = argv[i];
    args[k] = NULL;
    return py_main(k, args);
}
