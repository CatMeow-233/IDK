#include "w.h"
int main(void)
{
    struct w_token token = {.length = 2};
    w_take(&token, &token.length);
    return token.length == 3 ? 0 : 1;
}
