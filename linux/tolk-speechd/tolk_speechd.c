/*
 * Tolk.dll for Wine and Proton: the same functions as Tolk (github.com/dkager/tolk), spoken by Speech Dispatcher.
 *
 * The real Tolk looks for a Windows screen reader (NVDA, JAWS, SAPI). Under Proton there is none, so a mod that
 * speaks through Tolk is silent. This DLL is written from scratch against Tolk's public function list. It sends every
 * line over 127.0.0.1 to sf6access_speech_bridge.py, a small program on the Linux side that owns the connection to
 * Speech Dispatcher. The mod itself is not changed.
 *
 * Tolk_Output runs on the game's thread, so it only queues the line. One worker thread does all the networking.
 *
 * Wire protocol (UTF-8, one message per line):
 *   to the bridge:   "TOLK1"      first line of every connection
 *                    "I<text>"    stop talking and say this        "Q<text>"  say this after what is being said
 *                    "X"          stop talking
 *   from the bridge: "OK"         ready      "B1" talking      "B0" silent
 */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

#define EXPORT __declspec(dllexport)

#define DEFAULT_PORT 13647        /* also in sf6access_speech_bridge.py and install.py */
#define PORT_VARIABLE L"SF6ACCESS_SPEECH_PORT"
#define QUEUE_LIMIT 64            /* lines kept while the bridge can't be reached; the oldest go first */
#define LOAD_WAIT_MS 1500         /* Tolk_Load waits this long for the bridge, so the first line isn't late */
#define RETRY_MS 2000
#define UNLOAD_WAIT_MS 2000

typedef struct Line {
    struct Line *next;
    int length;
    char bytes[];
} Line;

static CRITICAL_SECTION lock;     /* guards first, last, queued */
static Line *first, *last;
static int queued;

static HANDLE worker, stop_event, connected_event;
static WSAEVENT wake_event;
static volatile LONG loaded, connected, speaking, pending;

static void clear_queue_locked(void)
{
    while (first) {
        Line *next = first->next;
        free(first);
        first = next;
    }
    last = NULL;
    queued = 0;
}

/* Queues one message. dropping: whatever still waits is out of date and never sent. */
static bool enqueue(char kind, const wchar_t *text, bool dropping)
{
    int size = text ? WideCharToMultiByte(CP_UTF8, 0, text, -1, NULL, 0, NULL, NULL) : 1;
    if (size <= 0) return false;
    Line *line = malloc(sizeof(Line) + (size_t)size + 2);
    if (!line) return false;
    line->next = NULL;
    line->bytes[0] = kind;
    if (text) WideCharToMultiByte(CP_UTF8, 0, text, -1, line->bytes + 1, size, NULL, NULL);
    line->length = 1 + size - 1;
    for (int i = 1; i < line->length; i++)   /* a line break would end the message */
        if (line->bytes[i] == '\n' || line->bytes[i] == '\r') line->bytes[i] = ' ';
    line->bytes[line->length++] = '\n';

    EnterCriticalSection(&lock);
    if (dropping) clear_queue_locked();
    if (queued >= QUEUE_LIMIT) {
        Line *oldest = first;
        first = first->next;
        if (!first) last = NULL;
        free(oldest);
        queued--;
    }
    if (last) last->next = line; else first = line;
    last = line;
    queued++;
    LeaveCriticalSection(&lock);
    WSASetEvent(wake_event);
    return true;
}

static bool stopping(void) { return WaitForSingleObject(stop_event, 0) == WAIT_OBJECT_0; }

static bool send_all(SOCKET s, const char *bytes, int length)
{
    while (length > 0) {
        int sent = send(s, bytes, length, 0);
        if (sent == SOCKET_ERROR) {
            if (WSAGetLastError() != WSAEWOULDBLOCK || stopping()) return false;
            Sleep(1);
            continue;
        }
        bytes += sent;
        length -= sent;
    }
    return true;
}

static bool send_queue(SOCKET s)
{
    for (;;) {
        EnterCriticalSection(&lock);
        Line *line = first;
        if (line) {
            first = line->next;
            if (!first) last = NULL;
            queued--;
        }
        LeaveCriticalSection(&lock);
        if (!line) return true;
        bool sent = send_all(s, line->bytes, line->length);
        free(line);
        if (!sent) return false;
    }
}

static unsigned short port_number(void)
{
    wchar_t text[16];
    DWORD length = GetEnvironmentVariableW(PORT_VARIABLE, text, 16);
    int port = length > 0 && length < 16 ? _wtoi(text) : 0;
    return (unsigned short)(port > 0 && port < 65536 ? port : DEFAULT_PORT);
}

static void handle_reply(const char *line)
{
    if (!strcmp(line, "OK")) {
        InterlockedExchange(&connected, 1);
        SetEvent(connected_event);
        WSASetEvent(wake_event);
    } else if (!strcmp(line, "B1")) {
        InterlockedExchange(&speaking, 1);
        InterlockedExchange(&pending, 0);
    } else if (!strcmp(line, "B0")) {
        InterlockedExchange(&speaking, 0);
        InterlockedExchange(&pending, 0);
    }
}

/* One connection, from connect to the moment it is lost or the DLL is unloaded. */
static void run_connection(void)
{
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return;
    struct sockaddr_in address = { .sin_family = AF_INET, .sin_port = htons(port_number()) };
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(s, (struct sockaddr *)&address, sizeof address) == SOCKET_ERROR) {
        closesocket(s);
        return;
    }
    BOOL on = TRUE;
    setsockopt(s, IPPROTO_TCP, TCP_NODELAY, (const char *)&on, sizeof on);
    WSAEVENT socket_event = WSACreateEvent();
    WSAEventSelect(s, socket_event, FD_READ | FD_CLOSE);   /* this also makes the socket non-blocking */

    char reply[64];
    size_t used = 0;
    bool alive = send_all(s, "TOLK1\n", 6);
    HANDLE events[3] = { stop_event, wake_event, socket_event };
    while (alive) {
        DWORD which = WaitForMultipleObjects(3, events, FALSE, INFINITE);
        if (which == WAIT_OBJECT_0) {
            if (connected) send_queue(s);
            break;
        }
        WSAResetEvent(wake_event);
        WSANETWORKEVENTS happened;
        WSAEnumNetworkEvents(s, socket_event, &happened);
        char data[256];
        for (;;) {
            int received = recv(s, data, sizeof data, 0);
            if (received == 0 || (received == SOCKET_ERROR && WSAGetLastError() != WSAEWOULDBLOCK)) alive = false;
            if (received <= 0) break;
            for (int i = 0; i < received; i++) {
                if (data[i] == '\n') {
                    reply[used] = 0;
                    handle_reply(reply);
                    used = 0;
                } else if (used < sizeof reply - 1) {
                    reply[used++] = data[i];
                }
            }
        }
        if (alive && connected && !send_queue(s)) alive = false;
    }
    InterlockedExchange(&connected, 0);
    InterlockedExchange(&speaking, 0);
    InterlockedExchange(&pending, 0);
    shutdown(s, SD_SEND);
    closesocket(s);
    WSACloseEvent(socket_event);
}

static DWORD WINAPI work(LPVOID unused)
{
    (void)unused;
    do run_connection(); while (WaitForSingleObject(stop_event, RETRY_MS) == WAIT_TIMEOUT);
    return 0;
}

EXPORT void __cdecl Tolk_Load(void)
{
    if (InterlockedCompareExchange(&loaded, 1, 0)) return;
    WSADATA data;
    if (WSAStartup(MAKEWORD(2, 2), &data)) {
        InterlockedExchange(&loaded, 0);
        return;
    }
    stop_event = CreateEventW(NULL, TRUE, FALSE, NULL);
    connected_event = CreateEventW(NULL, TRUE, FALSE, NULL);
    wake_event = WSACreateEvent();
    worker = CreateThread(NULL, 0, work, NULL, 0, NULL);
    WaitForSingleObject(connected_event, LOAD_WAIT_MS);
}

EXPORT bool __cdecl Tolk_IsLoaded(void) { return loaded != 0; }

EXPORT void __cdecl Tolk_Unload(void)
{
    if (!InterlockedCompareExchange(&loaded, 0, 1)) return;
    SetEvent(stop_event);
    /* A worker that doesn't end in time still uses these handles, so they are left to the process's own end. */
    if (WaitForSingleObject(worker, UNLOAD_WAIT_MS) != WAIT_OBJECT_0) return;
    CloseHandle(worker);
    CloseHandle(stop_event);
    CloseHandle(connected_event);
    WSACloseEvent(wake_event);
    EnterCriticalSection(&lock);
    clear_queue_locked();
    LeaveCriticalSection(&lock);
    WSACleanup();
}

/* SAPI has no meaning here. Mods call these before Tolk_Load, so they must exist. */
EXPORT void __cdecl Tolk_TrySAPI(bool try_sapi) { (void)try_sapi; }
EXPORT void __cdecl Tolk_PreferSAPI(bool prefer_sapi) { (void)prefer_sapi; }

EXPORT const wchar_t *__cdecl Tolk_DetectScreenReader(void) { return loaded && connected ? L"Speech Dispatcher" : NULL; }
EXPORT bool __cdecl Tolk_HasSpeech(void) { return loaded && connected; }
EXPORT bool __cdecl Tolk_HasBraille(void) { return false; }

EXPORT bool __cdecl Tolk_Speak(const wchar_t *text, bool interrupt)
{
    if (!loaded || !text || !*text) return false;
    if (!enqueue(interrupt ? 'I' : 'Q', text, interrupt)) return false;
    InterlockedExchange(&pending, connected);   /* counts as talking until the bridge says how it stands */
    return true;
}

EXPORT bool __cdecl Tolk_Output(const wchar_t *text, bool interrupt) { return Tolk_Speak(text, interrupt); }
EXPORT bool __cdecl Tolk_Braille(const wchar_t *text) { (void)text; return false; }
EXPORT bool __cdecl Tolk_IsSpeaking(void) { return loaded && (speaking || pending); }
EXPORT bool __cdecl Tolk_Silence(void) { return loaded && enqueue('X', NULL, true); }

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        InitializeCriticalSection(&lock);
    }
    return TRUE;
}
