#include "words.h"
int tokens(const char *s, int n)
{
    int at = 0, count = 0;
    while (at < n) {
        while (at < n && s[at] == ' ') {
            at++;
        }
        if (at < n) {
            count++;
            while (at < n && s[at] != ' ') {
                at++;
            }
        }
    }
    return count;
}
