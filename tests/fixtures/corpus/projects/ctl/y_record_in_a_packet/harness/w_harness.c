#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_packet packet = {1, "", 2};
    char tag[4] = {0}, text[4] = {0};
    for (int i = 0; i < 3; i++) { tag[i] = nondet_char(); text[i] = nondet_char(); }
    int got = w_fill(&packet, tag, text);
    LEANC_REACH("filled");
    assert(got == (tag[0] != 0) && packet.data[0] == tag[0] && packet.data[4] == text[0]);
    assert(packet.id == 1 && packet.more == 2);
    return 0;
}
