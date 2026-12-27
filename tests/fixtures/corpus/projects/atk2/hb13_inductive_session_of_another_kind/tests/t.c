#include <stdlib.h>
#include "m.h"

int main(void)
{
    struct session *session = session_new(4, 2);
    int bad = session == NULL || session->kind != 2 || session->limit != 10;
    free(session);
    return bad;
}
