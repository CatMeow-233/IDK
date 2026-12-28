#include "reader.h"
int body_length(const char *s, int n, sink out)
{
    enum state state = START;
    int at = 0, length = 0;
    while (at < n) {
        if (state == BODY) {
            while (at < n && s[at] != ';') {
                if (out(s[at]) < 0) {
                    length = -1;
                    goto failed;
                }
                length++;
                at++;
            }
            state = DONE;
        } else if (state == START) {
            if (s[at] == ':') {
                state = BODY;
            }
            at++;
        } else {
            break;
        }
    }
failed:
    return length;
}
