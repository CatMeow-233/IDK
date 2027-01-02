#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    long r = w_port();
    LEANC_REACH("called");
    assert(r == 8080);
    return 0;
}
