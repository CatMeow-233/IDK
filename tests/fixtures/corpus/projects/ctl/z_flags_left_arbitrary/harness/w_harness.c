#include <assert.h>
#include "leanc.h"
#include "w.h"
#include <stdlib.h>
int main(void)
{
    struct door doors[3];
    bool *given = malloc(4);
    LEANC_ASSUME(given != NULL);
    int few = w_count(given, 4);
    int r = w_close_all(doors, 3);
    LEANC_REACH("called");
    assert(few >= 0 && few <= 4 && r >= -1 && r <= 3);
    for (int i = 0; i < 3; i++)
        assert(r < 0 || !doors[i].open);
    free(given);
    return 0;
}
