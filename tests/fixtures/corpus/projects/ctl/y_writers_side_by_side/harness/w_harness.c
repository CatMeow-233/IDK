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
    int got = w_name(&card, text);
    LEANC_REACH("named");
    assert(got == 1 || got == 2);
    assert(card.name[0] == (first[0] || got == 1 ? first[0] : text[0]) && card.id[0] == '7' && card.nick[0] == 'n');
    return 0;
}
