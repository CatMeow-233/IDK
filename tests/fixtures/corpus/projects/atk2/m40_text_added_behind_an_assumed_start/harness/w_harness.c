#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[4] = {0}, first[3] = {0};
    for (int i = 0; i < 3; i++) text[i] = nondet_char();
    for (int i = 0; i < 2; i++) first[i] = nondet_char();
    struct w_card card = {"7", {0}, "nick"};
    for (int i = 0; i < 2; i++) card.name[i] = first[i];
    struct w_cursor cursor;
    LEANC_ASSUME(w_open(&cursor, card.name));
    int got = w_add(&cursor, text);
    LEANC_REACH("named");
    assert(got == 1);
    assert(card.name[0] == (first[0] ? first[0] : text[0]) && card.id[0] == '7');
    return 0;
}
