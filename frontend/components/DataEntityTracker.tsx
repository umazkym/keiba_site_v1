'use client';

import { useEffect } from 'react';
import { sendDataEntityViewEvent, type DataEntityEventType } from '@/lib/analytics';


type Props = {
    entityType: DataEntityEventType;
    entityId: string;
    sampleSize: number;
    indexable: boolean;
};

export function DataEntityTracker(props: Props) {
    useEffect(() => {
        sendDataEntityViewEvent({
            entity_type: props.entityType,
            entity_id: props.entityId,
            sample_size: props.sampleSize,
            indexable: props.indexable,
        });
    }, [
        props.entityId,
        props.entityType,
        props.indexable,
        props.sampleSize,
    ]);

    return null;
}
