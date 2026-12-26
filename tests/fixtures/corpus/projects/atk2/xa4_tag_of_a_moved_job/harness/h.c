#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[6] = {nondet_char(), nondet_char(), nondet_char(), nondet_char(), nondet_char(), 0};
    
    struct w_job from = {"", "", text, 7}, to;
    w_move(&to, &from);
    LEANC_REACH("moved");
    assert(to.used == 7 && to.text == text);
    return 0;
}
