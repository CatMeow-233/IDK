#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "w.h"

static void any_text(char *text, int room)
{
    for (int i = 0; i + 1 < room; i++)
        text[i] = nondet_char();
    text[room - 1] = '\0';
}

int main(void)
{
    struct user *user = malloc(sizeof *user);
    LEANC_ASSUME(user != NULL);
    any_text(user->first, sizeof user->first);
    any_text(user->last, sizeof user->last);
    size_t first = strlen(user->first), last = strlen(user->last);
    name_user(user);
    LEANC_REACH("named");
    assert(strlen(user->full) == first + last + (last != 0));
    assert(user->full[first] == (last != 0 ? ' ' : '\0') && strcmp(user->shown, user->first) == 0);
    free(user);

    char lines[4][6] = {"ann", "bob", "cy", ""};
    any_text(lines[3], sizeof lines[3]);
    char letter = lines[3][0];
    int at = nondet_int();
    LEANC_ASSUME(at >= 0 && at < 4);
    assert(remove_line(lines, 4, at) == 3);
    LEANC_REACH("removed");
    assert(at == 3 || lines[2][0] == letter);
    return 0;
}
