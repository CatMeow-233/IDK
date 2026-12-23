#include <assert.h>
#include <string.h>

#include "leanc.h"
#include "str_trim.h"

#define LEN 7

static int is_blank_char(char c)
{
    return c == ' ' || (c >= '\t' && c <= '\r');
}

int main(void)
{
    char s[LEN + 1];
    char orig[LEN + 1];
    for (int i = 0; i < LEN; i++) {
        s[i] = nondet_char();
        orig[i] = s[i];
    }
    s[LEN] = '\0';
    orig[LEN] = '\0';

    char *r = str_trim(s);
    LEANC_REACH("after_call");
    assert(r == s);

    size_t first = 0;
    while (is_blank_char(orig[first])) {
        first++;
    }
    size_t n = strlen(s);
    if (n > 0) {
        LEANC_REACH("non_empty");
        assert(!is_blank_char(s[0]) && !is_blank_char(s[n - 1]));
    }
    for (size_t i = 0; i < n; i++) {
        assert(s[i] == orig[first + i]);
    }
    for (size_t i = first + n; i < LEN && orig[i] != '\0'; i++) {
        assert(is_blank_char(orig[i]));
    }
    return 0;
}
