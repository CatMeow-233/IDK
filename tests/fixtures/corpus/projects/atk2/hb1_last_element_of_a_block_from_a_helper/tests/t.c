#include "scores.h"
int main(void)
{
    const int scores[SCORES] = {3, 1, 4, 1};
    return last_score(scores, 2) != 0 || last_score(scores, 4) != 1;
}
