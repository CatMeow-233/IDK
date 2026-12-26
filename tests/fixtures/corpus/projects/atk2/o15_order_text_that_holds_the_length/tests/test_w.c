#include "w.h"
int main(void)
{
    struct w_token token = {.length = 2};
    w_read(&token);
    return token.length == 3 ? 0 : 1;
}
