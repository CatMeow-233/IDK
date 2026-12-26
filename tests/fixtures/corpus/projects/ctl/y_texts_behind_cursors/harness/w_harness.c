#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[4] = {0};
    for (int i = 0; i < 3; i++) text[i] = nondet_char();
    struct w_command command = {"", {"", ""}, "", 0};
    int got = w_tidy(&command, text);
    LEANC_REACH("tidied");
    assert(got <= 3 && command.count <= 2);
    return 0;
}
