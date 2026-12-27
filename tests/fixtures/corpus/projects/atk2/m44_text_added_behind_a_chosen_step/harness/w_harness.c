#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[4] = {0};
    for (int i = 0; i < 3; i++) text[i] = nondet_char();
    struct w_card card = {"7", "Ada", "nick"};
    int got = w_name(&card, text);
    LEANC_REACH("named");
    assert(got == 1);
    assert(card.name[0] == 'A' && card.id[0] == '7');
    return 0;
}
