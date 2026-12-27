#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char word[3] = {0};
    for (int i = 0; i < 2; i++) word[i] = nondet_char();
    struct w_card card = {"7", "Ada", "nick"};
    int got = w_fill(&card, word);
    LEANC_REACH("filled");
    assert(got == 1);
    assert(card.id[0] == 'a' && card.nick[0] == 'n');
    return 0;
}
