"""The single actual-play eligibility rule used by every independent speaker round."""

POLICY = (
    'shared-pitch-acceptance-order-v1: a group that has been stored at the speaker '
    'may play once every earlier-accepted group that shares at least one pitch with it '
    'has already played at the speaker; a share-pitch predecessor that has played but '
    'whose receipt the performance desk has not collected still counts as played, so '
    'collection is never required for eligibility; groups with no shared pitch never '
    'block one another'
)
