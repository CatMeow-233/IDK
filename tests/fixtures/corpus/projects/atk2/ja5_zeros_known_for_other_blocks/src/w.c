#include <stdlib.h>
#include "w.h"
uint32_t session_kind(size_t count, uint32_t kind)
{
    struct session *sessions = calloc(1, sizeof *sessions * count);
    int *pairs = malloc((count + 1) * 2 * sizeof(int));
    if (sessions == NULL || pairs == NULL) {
        free(sessions);
        free(pairs);
        return 0;
    }
    pairs[2 * count + 1] = 3;
    sessions->kind = 1;
    sessions->limit = 10;
    if (kind != 1) {
        sessions->kind = kind;
    }
    if (kind == 77) {
        sessions->limit = 100;
    }
    uint32_t result = sessions->kind;
    free(sessions);
    free(pairs);
    return result;
}
