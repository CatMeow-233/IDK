#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[6] = {0};
    for (int i = 0; i < 5; i++) text[i] = nondet_char();
    struct w_input input = {"", {"", ""}, 0};
    int got = w_run(&input, text);
    LEANC_REACH("read");
    assert(got >= 0 && got <= 3 && input.count <= 2);
    return 0;
}
