#include "w.h"
int main(void)
{
    struct w_out out = {.used = 0};
    struct w_token tokens[1] = {{1, "a"}};
    w_emit(&out, tokens + 1, tokens + 1, NULL, 0, 7);
    return out.used == 5 && out.codes[0] == -1 && out.codes[4] == -1 ? 0 : 1;
}
